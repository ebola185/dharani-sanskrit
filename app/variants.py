"""自動尋找同一咒語的其他版本。

做法：從主版本挑出幾個少見的句子當探針，到 CBETA 全文搜尋，
統計哪些經卷被多個探針命中，再抓回來抽出咒文，用音類相似度挑出最像的那一部咒。
不同譯者用字差異大時（例如不空的「嚩路枳帝」），中文探針會漏掉，
因此另外支援用經題關鍵字搜尋（title_query）與手動加入經號（extra）。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .align import similarity
from .cbeta import CbetaClient
from .extract import Dharani, extract_dharanis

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
                  extra: list[tuple[str, int]] | None = None, limit: int = 8, min_score: float = 0.45) -> dict:
    _, groups = extract_dharanis(client.juan_html(work, juan))
    base = groups[index]
    probes = pick_probes(base)
    cands = [c for c in search_candidates(client, probes, title_query) if not (c.work == work and c.juan == juan)]
    picked = cands[:limit]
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
                         "accepted": score >= min_score, "segments": [s.text for s in g.segments]})
    variants.sort(key=lambda v: -v.get("score", 0))
    return {"base": {"work": work, "juan": juan, "index": index, "segments": [s.text for s in base.segments]},
            "probes": probes, "variants": variants}
