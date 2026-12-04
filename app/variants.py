"""自動尋找同一咒語的其他版本。

做法：從主版本挑出幾個少見的句子當探針，到 CBETA 全文搜尋，
統計哪些經卷被多個探針命中，再抓回來抽出咒文，用音類相似度挑出最像的那一部咒。
不同譯者用字差異大時（例如不空的「嚩路枳帝」），中文探針會漏掉，
因此另外支援用經題關鍵字搜尋（title_query）與手動加入經號（extra）。
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .align import similarity
from .cbeta import CbetaClient
from .extract import Dharani, Segment, extract_dharanis

COMMON = {"娑婆訶", "南無", "唵", "怛姪他", "摩訶", "薩婆訶", "娑嚩賀"}


def pick_probes(d: Dharani, k: int = 5) -> list[str]:
    segs = [s.text for s in d.segments if 4 <= len(s.text) <= 8 and s.text not in COMMON]
    seen, uniq = set(), []
    for s in segs:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    if len(uniq) <= k:
        return uniq
    step = len(uniq) / k
    return [uniq[int(i * step)] for i in range(k)]


@dataclass
class Candidate:
    work: str
    juan: int
    title: str
    byline: str
    hits: int


def search_candidates(client: CbetaClient, probes: list[str], title_query: str | None = None,
                      rows: int = 50) -> list[Candidate]:
    hits: Counter = Counter()
    meta: dict[tuple[str, int], dict] = {}
    queries = list(probes) + ([title_query] if title_query else [])
    for q in queries:
        res = client.search(q, rows=rows)
        for r in res.get("results", []):
            key = (r["work"], int(r["juan"]))
            hits[key] += 1
            meta.setdefault(key, r)
    out = [Candidate(w, j, meta[(w, j)].get("title", ""), meta[(w, j)].get("byline", ""), n)
           for (w, j), n in hits.items()]
    out.sort(key=lambda c: (-c.hits, c.work))
    return out


TITLE_CORE = re.compile(r"(.{0,4}(?:陀羅尼|神咒|神呪|真言|心經|咒|呪))")


def title_hint(title: str) -> str | None:
    """從經名取出咒名核心，例如「千手千眼觀世音菩薩大悲心陀羅尼經」→「菩薩大悲心陀羅尼」。"""
    m = TITLE_CORE.findall(title or "")
    if m:
        return m[-1][-8:]
    return title if title and len(title) <= 10 else None


def title_candidates(client: CbetaClient, hint: str, rows: int = 20) -> list[Candidate]:
    out = []
    for r in client.title_search(hint, rows=rows).get("results", []):
        out.append(Candidate(r["work"], int(r.get("juan") or 1), r.get("content", ""), r.get("byline", ""), 1))
    return out


def best_match(base: Dharani, groups: list[Dharani]) -> tuple[Dharani | None, float]:
    best, score = None, 0.0
    for g in groups:
        if len(g.segments) < 2 and len(g.text) < 20:
            continue
        s = similarity(base.text, g.text)
        if s > score:
            best, score = g, s
    return best, score


def find_variants(client: CbetaClient, work: str, juan: int, index: int = 0, title_query: str | None = None,
                  extra: list[tuple[str, int]] | None = None, limit: int = 8, min_score: float = 0.45,
                  base_segments: list[str] | None = None) -> dict:
    base_title = ""
    if work:
        base_title, groups = extract_dharanis(client.juan_html(work, juan))
    if base_segments:
        base = Dharani(index=index, context="", segments=[Segment(text=t) for t in base_segments])
    else:
        base = groups[index]
    probes = pick_probes(base)
    cands = [c for c in search_candidates(client, probes, title_query) if not (c.work == work and c.juan == juan)] if probes or title_query else []
    picked = cands[:limit]
    # 不同譯者用字差太多時，中文探針找不到；再用經名核心找同名經典
    hint = title_hint(base_title)
    if hint:
        for c in title_candidates(client, hint):
            if not (c.work == work and c.juan == juan) and not any(p.work == c.work and p.juan == c.juan for p in picked):
                picked.append(c)
            if len(picked) >= limit * 2:
                break
    for w, j in extra or []:
        if not any(c.work == w and c.juan == j for c in picked):
            picked.append(Candidate(w, j, "", "", 0))
    variants = []
    for c in picked:
        try:
            title, gs = extract_dharanis(client.juan_html(c.work, c.juan))
        except Exception as e:  # noqa: BLE001  單一經卷失敗不影響其他
            variants.append({"work": c.work, "juan": c.juan, "error": str(e)})
            continue
        g, score = best_match(base, gs)
        if g is None:
            continue
        variants.append({"work": c.work, "juan": c.juan, "title": title or c.title, "byline": c.byline,
                         "probe_hits": c.hits, "dharani_index": g.index, "score": round(score, 3),
                         "accepted": score >= min_score, "segments": [s.text for s in g.segments],
                         "split_method": g.split_method})
    variants.sort(key=lambda v: -v.get("score", 0))
    return {"base": {"work": work, "juan": juan, "index": index, "segments": [s.text for s in base.segments]},
            "probes": probes, "title_hint": hint, "variants": variants}
