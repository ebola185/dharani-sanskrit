"""CBETA 搜尋與抓取。

來源優先順序（2026-12-04 實測，見 docs/cbeta_api.md）：
1. CBETA API（cbdata.dila.edu.tw）：搜尋、上下文、經目、整卷。
2. GitHub 上的 TEI P5 XML（cbeta-org/xml-p5）：抓整卷的備援；另外可指定本機 clone
   的資料夾（環境變數 MANTRA_XML_P5_DIR）做離線搜尋。
3. cbetaonline 網頁：與 API 同一主機，API 連不上時網頁通常也連不上，因此不實作。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from mantra.cbeta import endpoints as ep
from mantra.cbeta.http import CachedHttp, FetchError
from mantra.cbeta.models import PUNCT_CHARS, Juan, Paragraph, SearchHit
from mantra.cbeta.parser import list_juans_in_xml, parse_juan_html, parse_xml_p5
from mantra.paths import DATA_DIR

WORK_RE = re.compile(r"^([A-Z]+)(\d+[A-Za-z]?)$")


CANON_ORDER = {"T": 0, "X": 1}  # 大正藏優先，卍續藏次之，其他藏經在後


def canon_rank(work: str) -> int:
    """排序用：T（大正藏）→ X（卍續藏）→ 其他。"""
    m = re.match(r"^([A-Za-z]+)", work or "")
    return CANON_ORDER.get(m.group(1).upper(), 2) if m else 3


def normalize_work(work: str) -> str:
    """'t251' → 'T0251'；'T0251' 不變。"""
    w = work.strip().upper()
    m = re.match(r"^([A-Z]+)(\d+)([A-Z]?)$", w)
    if not m:
        raise ValueError(f"看不懂的經號：{work}（範例：T0251）")
    canon, num, suffix = m.groups()
    width = 4 if canon in ("T", "X") else len(num)
    return f"{canon}{num.zfill(width)}{suffix.lower()}"


def vol_from_file(file_id: str) -> str:
    m = re.match(r"([A-Z]+\d+)n", file_id or "")
    return m.group(1) if m else ""


def strip_for_match(s: str) -> str:
    return "".join(ch for ch in s if ch not in PUNCT_CHARS and not ch.isspace())


class CbetaClient:
    def __init__(
        self,
        http: CachedHttp | None = None,
        *,
        xml_dir: str | Path | None = None,
        volumes_file: Path | None = None,
    ) -> None:
        self.http = http or CachedHttp()
        xml_dir = xml_dir or os.environ.get("MANTRA_XML_P5_DIR")
        self.xml_dir = Path(xml_dir) if xml_dir else None
        self.volumes_file = volumes_file or DATA_DIR / "cbeta_volumes.yaml"
        self._volumes: dict[str, str] | None = None
        self.log: list[str] = []  # 使用了哪些來源，給 CLI 顯示

    # -- 經號 → 冊別 ------------------------------------------------------
    @property
    def volumes(self) -> dict[str, str]:
        if self._volumes is None:
            if self.volumes_file.exists():
                self._volumes = yaml.safe_load(self.volumes_file.read_text(encoding="utf-8")) or {}
            else:
                self._volumes = {}
        return self._volumes

    def remember_volume(self, work: str, vol: str) -> None:
        if vol and self.volumes.get(work) != vol:
            self.volumes[work] = vol
            self.volumes_file.parent.mkdir(parents=True, exist_ok=True)
            self.volumes_file.write_text(
                "# 經號 → 冊別（工具自動記錄，抓 GitHub XML 時需要）\n"
                + yaml.safe_dump(dict(sorted(self.volumes.items())), allow_unicode=True),
                encoding="utf-8",
            )

    # -- API --------------------------------------------------------------
    def work_info(self, work: str) -> dict:
        work = normalize_work(work)
        data = self.http.get_json(ep.WORKS, {"work": work})
        if not data.get("results"):
            raise FetchError(f"CBETA 查無此經號：{work}")
        info = data["results"][0]
        self.remember_volume(work, info.get("vol", ""))
        return info

    def kwic(self, keyword: str, work: str, juan: int | None = None, around: int = 15) -> list[tuple[str, str]]:
        params = {"q": keyword, "work": normalize_work(work), "around": around}
        if juan:
            params["juan"] = juan
        data = self.http.get_json(ep.KWIC, params)
        return [(r.get("lb", ""), r.get("kwic", "")) for r in data.get("results", [])]

    def search(
        self, keyword: str, *, rows: int = 10, start: int = 0, contexts: bool = True, around: int = 15
    ) -> tuple[int, list[SearchHit]]:
        """全文檢索。回傳（總筆數, 本頁結果）。contexts=True 時每筆再查行號與上下文。"""
        try:
            data = self.http.get_json(ep.SEARCH, {"q": keyword, "rows": rows, "start": start})
        except FetchError:
            if self.xml_dir:
                self.log.append(f"CBETA API 無法連線，改用本機 XML：{self.xml_dir}")
                hits = self.search_local(keyword, limit=rows)
                hits.sort(key=lambda h: canon_rank(h.work))
                return len(hits), hits
            raise
        self.log.append("來源：CBETA API")
        hits = []
        for r in data.get("results", []):
            hit = SearchHit(
                work=r.get("work", ""),
                juan=int(r.get("juan") or 1),
                title=r.get("title", ""),
                byline=r.get("byline", ""),
                dynasty=r.get("time_dynasty", ""),
                vol=vol_from_file(r.get("file", "")),
                term_hits=int(r.get("term_hits") or 0),
            )
            self.remember_volume(hit.work, hit.vol)
            if contexts:
                hit.contexts = self.kwic(keyword, hit.work, hit.juan, around)
            hits.append(hit)
        hits.sort(key=lambda h: canon_rank(h.work))  # 穩定排序：同一部藏經內維持原本順序
        return int(data.get("num_found", len(hits))), hits

    def search_title(self, title: str, rows: int = 30) -> list[dict]:
        """經名檢索：回傳 [{work, juan（卷數）, title, byline, dynasty}]。"""
        data = self.http.get_json(ep.SEARCH_TITLE, {"q": title, "rows": rows})
        out = []
        for r in data.get("results", []):
            out.append({
                "work": r.get("work", ""), "juans": int(r.get("juan") or 1),
                "title": r.get("content", ""), "byline": r.get("byline", ""),
                "dynasty": r.get("time_dynasty", ""),
            })
        return out

    def search_similar(self, text: str) -> list[tuple[str, int, str]]:
        """相似段落檢索：回傳 [(work, juan, 行號)]。"""
        data = self.http.get_json(ep.SEARCH_SIMILAR, {"q": text})
        out = []
        for r in data.get("results", []):
            m = re.search(r"_p(\w+)$", r.get("linehead", "") or "")
            out.append((r.get("work", ""), int(r.get("juan") or 1), m.group(1) if m else ""))
        return out

    # -- 抓整卷 -----------------------------------------------------------
    def fetch(self, work: str, juan: int = 1, *, source: str = "auto", vol: str | None = None) -> Juan:
        """取得整卷。source：auto（先 API，失敗改 XML）、api、xml。"""
        work = normalize_work(work)
        errors = []
        if source in ("auto", "api"):
            try:
                return self._fetch_api(work, juan)
            except FetchError as e:
                if source == "api":
                    raise
                errors.append(f"API：{e}")
                self.log.append("CBETA API 無法連線，改用 GitHub 上的 XML。")
        try:
            juan_obj = self._fetch_xml(work, juan, vol)
        except FetchError as e:
            errors.append(f"XML：{e}")
            raise FetchError("；".join(errors)) from e
        return juan_obj

    def _fetch_api(self, work: str, juan: int) -> Juan:
        data = self.http.get_json(ep.JUANS, {"work": work, "juan": juan})
        if not data.get("results"):
            raise FetchError(f"CBETA 查無 {work} 第 {juan} 卷")
        j = parse_juan_html(data["results"][0], work, juan)
        try:
            info = self.work_info(work)
        except FetchError:
            info = {}
        j.vol = info.get("vol", "") or self.volumes.get(work, "")
        j.title = info.get("title", j.title)
        j.byline = info.get("byline", "")
        j.dynasty = info.get("time_dynasty", "")
        j.source_url = f"{ep.JUANS}?work={work}&juan={juan}"
        self.log.append("來源：CBETA API")
        return j

    def xml_url(self, work: str, vol: str) -> str:
        canon = WORK_RE.match(work).group(1)
        return f"{ep.XML_P5_RAW}/{canon}/{vol}/{vol}n{work[len(canon):]}.xml"

    def _find_vol(self, work: str, vol: str | None) -> str:
        if vol:
            return vol.upper()
        if work in self.volumes:
            return self.volumes[work]
        try:
            return self.work_info(work).get("vol", "")
        except FetchError as e:
            raise FetchError(
                f"不知道 {work} 在第幾冊，請加上 --vol（例如 --vol T20）。（查詢經目失敗：{e}）"
            ) from e

    def _fetch_xml(self, work: str, juan: int, vol: str | None) -> Juan:
        vol = self._find_vol(work, vol)
        if self.xml_dir:
            canon = WORK_RE.match(work).group(1)
            local = self.xml_dir / canon / vol / f"{vol}n{work[len(canon):]}.xml"
            if local.exists():
                data, url = local.read_bytes(), str(local)
            else:
                url = self.xml_url(work, vol)
                data = self.http.get_bytes(url)
        else:
            url = self.xml_url(work, vol)
            data = self.http.get_bytes(url)
        if juan not in list_juans_in_xml(data):
            raise FetchError(f"{work} 沒有第 {juan} 卷")
        j = parse_xml_p5(data, juan)
        j.source_url = url
        self.remember_volume(work, vol)
        self.log.append(f"來源：GitHub CBETA XML（{url}）")
        return j

    # -- 本機 XML 搜尋（離線備援）-----------------------------------------
    def search_local(self, keyword: str, *, limit: int = 50) -> list[SearchHit]:
        if not self.xml_dir:
            raise FetchError("沒有設定本機 XML 資料夾（MANTRA_XML_P5_DIR）")
        target = strip_for_match(keyword)
        need = set(target)
        hits: list[SearchHit] = []
        for path in sorted(self.xml_dir.rglob("*.xml")):
            raw = path.read_bytes()
            text = raw.decode("utf-8", errors="ignore")
            if not all(ch in text for ch in need):
                continue  # 快速過濾：缺任何一個字就不可能命中
            m = re.match(r"([A-Z]+)(\d+)n(\w+)", path.stem)
            if not m:
                continue
            work, vol = f"{m.group(1)}{m.group(3)}", f"{m.group(1)}{m.group(2)}"
            for juan in list_juans_in_xml(raw):
                j = parse_xml_p5(raw, juan)
                ctx = [(lb, s) for p in j.paragraphs for lb, s in find_in_paragraph(p, target)]
                if ctx:
                    hits.append(SearchHit(work, juan, j.title, j.byline, "", vol, len(ctx), ctx))
                    if len(hits) >= limit:
                        return hits
        return hits


def find_in_paragraph(p: Paragraph, target: str, around: int = 15) -> list[tuple[str, str]]:
    """在段落中找關鍵字（忽略夾注與標點），回傳（行號, 含夾注的上下文）。"""
    from mantra.cbeta.models import CHAR, GAIJI, NOTE

    chars = [(i, t) for i, t in enumerate(p.tokens) if t.kind in (CHAR, GAIJI)]
    plain = "".join(t.text for _, t in chars)
    out = []
    start = plain.find(target)
    while start >= 0:
        first_idx = chars[start][0]
        last_idx = chars[start + len(target) - 1][0]
        lo, hi = max(0, first_idx - around), min(len(p.tokens), last_idx + around + 1)
        ctx = "".join(
            f"({t.text})" if t.kind == NOTE else t.text
            for t in p.tokens[lo:hi]
            if t.kind != "noteref"
        )
        out.append((p.tokens[first_idx].lb, ctx))
        start = plain.find(target, start + 1)
    return out
