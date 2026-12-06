"""自動搜尋同一咒語在不同經典、不同譯者的版本。

輸入可以是：咒語名稱（查 config/mantra_aliases.yaml）、一段咒文、或 CBETA 位置
（如 T0251:0848c21 或 T1050:4:0062c24，中間的數字是卷）。

候選來源：
1. 別名表中的經名 → CBETA 經名檢索（/search/title）
2. 特徵片段：從咒文取 4 字片段（避開唵、娑婆訶這類常見字）做全文檢索；
   若底本有宋元明等異讀，也用異讀組出片段
3. CBETA 相似段落檢索（/search/similar）
抓回各卷後，用中古音相似度在段落中找出最像的片段，評分排序，交給使用者勾選。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from mantra.cbeta.client import CbetaClient, normalize_work
from mantra.cbeta.http import FetchError
from mantra.cbeta.models import CHAR, GAIJI, Juan, Paragraph
from mantra.paths import CONFIG_DIR
from mantra.segment.aligner import locate
from mantra.segment.splitter import Unit, parse_paragraph, parse_text, raw_span
from mantra.variants.normalize import Phonology, default_phonology

LOC_RE = re.compile(r"^([A-Za-z]+\d+[A-Za-z]?)(?:[:：](\d+))?[:：](\d{4}[abc]\d{2})$")

# 咒語中極常見、不適合當搜尋特徵的字
COMMON = set("唵娑婆訶薩莎沙南無謨曩莫囉羅怛姪他也耶夜野阿摩吽泮吒曳哆多那娜尼伽迦地提毘")

DEFAULT_THRESHOLD = 0.5
NON_DHARANI_PENALTY = 0.2


@dataclass
class Seed:
    name: str
    units: list[Unit]
    raw: str  # 含夾注、標點的原文
    source: str  # 說明種子從哪裡來
    work: str = ""
    juan: int = 0
    lb_start: str = ""
    alternates: list[str] = field(default_factory=list)  # 依校勘異讀組出的其他寫法
    work_titles: list[str] = field(default_factory=list)

    @property
    def hanzi(self) -> str:
        return "".join(u.char for u in self.units)


@dataclass
class Candidate:
    work: str
    juan: int
    title: str
    byline: str
    dynasty: str
    vol: str
    lb_start: str
    lb_end: str
    units: list[Unit]
    raw: str
    score: float
    found_by: set[str] = field(default_factory=set)
    citation: str = ""
    is_seed: bool = False

    @property
    def hanzi(self) -> str:
        return "".join(u.char for u in self.units)


def load_aliases(path: Path | None = None) -> dict:
    p = path or CONFIG_DIR / "mantra_aliases.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def match_alias(query: str, aliases: dict) -> tuple[str, dict] | None:
    q = query.strip()
    for key, entry in aliases.items():
        names = [key] + list(entry.get("names", [])) + list(entry.get("aliases", []))
        if q in names:
            return key, entry
    return None


def _dynasty(byline: str) -> str:
    m = re.match(r"^(\S+)\s", byline or "")
    return m.group(1) if m else ""


def _paragraph_at(j: Juan, lb: str) -> Paragraph | None:
    hits = [p for p in j.paragraphs if p.start_lb <= lb <= p.end_lb]
    hits.sort(key=lambda p: (p.kind != "dharani", p.start_lb != lb))
    return hits[0] if hits else None


def _alternates(j: Juan, par: Paragraph) -> list[str]:
    """把校勘異讀（如宋元明本）套進去，組出其他寫法。只處理字數相同的替換。"""
    by_wit: dict[str, dict[str, str]] = {}
    for app_id in {t.app for t in par.tokens if t.app}:
        app = j.apparatus.get(app_id)
        if not app:
            continue
        for r in app.readings:
            if len(r.text) == len(app.lem.text) and r.text:
                by_wit.setdefault(" ".join(r.witnesses), {})[app_id] = r.text
    alts = []
    for repl in by_wit.values():
        out, used = [], {}
        for t in par.tokens:
            if t.kind not in (CHAR, GAIJI) or t.text in "「」『』":
                continue
            if t.app in repl:
                k = used.get(t.app, 0)
                out.append(repl[t.app][k] if k < len(repl[t.app]) else t.text)
                used[t.app] = k + 1
            else:
                out.append(t.text)
        alts.append("".join(out))
    return sorted(set(alts))


def resolve_seed(query: str, client: CbetaClient, aliases: dict | None = None) -> Seed:
    aliases = load_aliases() if aliases is None else aliases
    alias = match_alias(query, aliases)
    titles: list[str] = []
    name = query
    if alias:
        key, entry = alias
        name = (entry.get("names") or [key])[0]
        titles = list(entry.get("work_titles", []))
        if not entry.get("seed"):
            raise ValueError(f"別名表中的「{key}」沒有設定 seed（咒文所在位置），請在 config/mantra_aliases.yaml 補上")
        query = entry["seed"]

    m = LOC_RE.match(query.strip())
    if m:
        work, juan, lb = normalize_work(m.group(1)), int(m.group(2) or 1), m.group(3)
        j = client.fetch(work, juan)
        par = _paragraph_at(j, lb)
        if par is None:
            raise ValueError(f"{work} 第 {juan} 卷找不到行號 {lb}")
        p = parse_paragraph(par)
        raw = raw_span(par, p, 0, len(p.units) - 1)
        return Seed(name, p.units, raw, f"{work} 卷{juan} {lb}", work, juan, par.start_lb,
                    _alternates(j, par), titles)
    p = parse_text(query)
    if not alias:
        from mantra.names import short_name
        name = short_name(query)  # 貼整段咒文時，名稱只取開頭
    return Seed(name, p.units, query, "使用者輸入", work_titles=titles)


def feature_ngrams(hanzi: str, n: int = 4, limit: int = 6) -> list[str]:
    """挑出最有辨識度、且分散在咒文各處的 n 字片段。"""
    if len(hanzi) <= n:
        return [hanzi] if hanzi else []
    windows = []
    for i in range(len(hanzi) - n + 1):
        w = hanzi[i: i + n]
        common = sum(ch in COMMON for ch in w)
        if common <= 1 and len(set(w)) > 1:
            windows.append((common, i, w))
    if not windows and n > 3:
        return feature_ngrams(hanzi, n - 1, limit)
    windows.sort()
    chosen: list[tuple[int, str]] = []
    for _, i, w in windows:
        if all(abs(i - j) >= n for j, _ in chosen) and w not in [c for _, c in chosen]:
            chosen.append((i, w))
        if len(chosen) >= limit:
            break
    return [w for _, w in sorted(chosen)]


class VariantFinder:
    def __init__(self, client: CbetaClient, ph: Phonology | None = None, *, rows: int = 20,
                 max_fetch: int = 40, threshold: float = DEFAULT_THRESHOLD, progress=None) -> None:
        self.client = client
        self.ph = ph or default_phonology()
        self.rows = rows
        self.max_fetch = max_fetch
        self.threshold = threshold
        self.progress = progress or (lambda msg: None)
        self.log: list[str] = []

    def _try(self, what: str, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except FetchError as e:
            reason = str(e).split("：")[0]
            self.log.append(f"{what}失敗（{reason}）")
            return None

    def gather(self, seed: Seed) -> dict[tuple[str, int], set[str]]:
        """收集要檢查的（經號, 卷）與它們的來源。"""
        found: dict[tuple[str, int], set[str]] = {}

        def add(work: str, juan: int, why: str) -> None:
            if work:
                found.setdefault((work, juan), set()).add(why)

        if seed.work:
            add(seed.work, seed.juan, "種子")
        for t in seed.work_titles:
            self.progress(f"經名檢索：{t}")
            for r in self._try(f"經名檢索「{t}」", self.client.search_title, t) or []:
                if r["juans"] <= 3:  # 大部頭的經（如大般若經 600 卷）不整部抓
                    for k in range(1, r["juans"] + 1):
                        add(r["work"], k, f"經名：{t}")
        grams: list[str] = []
        for text in [seed.hanzi] + seed.alternates:
            for g in feature_ngrams(text):
                if g not in grams:
                    grams.append(g)
        for g in grams:
            self.progress(f"全文檢索：{g}")
            res = self._try(f"全文檢索「{g}」", self.client.search, g, rows=self.rows, contexts=False)
            for h in (res[1] if res else []):
                add(h.work, h.juan, f"片段：{g}")
        if len(seed.hanzi) >= 6:
            self.progress("相似段落檢索")
            for work, juan, _ in self._try("相似段落檢索", self.client.search_similar, seed.hanzi[:50]) or []:
                add(work, juan, "相似段落")
        return found

    def score_juan(self, seed: Seed, j: Juan, found_by: set[str]) -> list[Candidate]:
        seed_chars = [u.char for u in seed.units]
        out = []
        for par in j.paragraphs:
            p = parse_paragraph(par)
            if len(p.units) < max(2, len(seed_chars) // 3):
                continue
            chars = [u.char for u in p.units]
            sim, start, end = locate(seed_chars, chars, self.ph)
            if end < start:
                continue
            score = round(0.75 * sim + 0.25 * self._code_overlap(seed_chars, chars[start: end + 1]), 3)
            # 沒有標記為咒語的段落（一般經文）較容易誤中，門檻提高
            need = self.threshold + (0 if par.kind == "dharani" else NON_DHARANI_PENALTY)
            if score < need:
                continue
            if par.kind == "dharani" and (end - start + 1) >= 0.5 * len(p.units):
                # 咒語段落大部分都對上時，整段收進來，讓多出的部分（如開頭的唵）顯示為增字
                start, end = 0, len(p.units) - 1
            units = p.units[start: end + 1]
            lb_s, lb_e = units[0].lb, units[-1].lb
            out.append(Candidate(
                work=j.work, juan=j.juan, title=j.title, byline=j.byline,
                dynasty=j.dynasty or _dynasty(j.byline), vol=j.vol, lb_start=lb_s, lb_end=lb_e,
                units=units, raw=raw_span(par, p, start, end), score=score, found_by=set(found_by),
                citation=j.citation(lb_s, lb_e),
                is_seed=(j.work == seed.work and j.juan == seed.juan and par.start_lb == seed.lb_start),
            ))
        return out

    def _code_overlap(self, a: list[str], b: list[str]) -> float:
        def grams(chars):
            codes = [self.ph.code(c) for c in chars]
            return {tuple(codes[i: i + 2]) for i in range(len(codes) - 1)} or {tuple(codes)}
        ga, gb = grams(a), grams(b)
        return len(ga & gb) / len(ga | gb)

    def find(self, seed: Seed) -> list[Candidate]:
        found = self.gather(seed)
        order = sorted(found.items(), key=lambda kv: (-("種子" in kv[1]), -len(kv[1]), kv[0]))
        if len(order) > self.max_fetch:
            self.log.append(f"候選卷數 {len(order)} 超過上限 {self.max_fetch}，只檢查前 {self.max_fetch} 卷")
            order = order[: self.max_fetch]
        cands: list[Candidate] = []
        for n, ((work, juan), why) in enumerate(order, 1):
            self.progress(f"檢查 {n}/{len(order)}：{work} 卷{juan}")
            j = self._try(f"抓取 {work} 卷{juan}", self.client.fetch, work, juan)
            if j is not None:
                cands += self.score_juan(seed, j, why)
        # 同一位置只留一筆
        uniq: dict[tuple, Candidate] = {}
        for c in cands:
            key = (c.work, c.juan, c.lb_start, c.hanzi)
            if key not in uniq or c.score > uniq[key].score:
                uniq[key] = c
        from mantra.cbeta.client import canon_rank
        return sorted(uniq.values(), key=lambda c: (canon_rank(c.work), not c.is_seed, -c.score, c.work, c.lb_start))
