"""整理 CBETA 搜尋結果：經名相符的放最前面，全文結果依部類篩選、依經合併，並標出哪些卷有咒文。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .cbeta import CbetaClient
from .extract import extract_dharanis

_dharani_cache: dict[tuple[str, int], int] = {}


def dharani_count(client: CbetaClient, work: str, juan: int) -> int:
    key = (work, juan)
    if key not in _dharani_cache:
        try:
            _dharani_cache[key] = len(extract_dharanis(client.juan_html(work, juan))[1])
        except Exception:  # noqa: BLE001
            _dharani_cache[key] = -1
    return _dharani_cache[key]


def _counts(client: CbetaClient, keys: list[tuple[str, int]]) -> dict[tuple[str, int], int]:
    keys = list(dict.fromkeys(keys))
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(zip(keys, ex.map(lambda k: dharani_count(client, *k), keys)))


def smart_search(client: CbetaClient, q: str, category: str | None = None, page: int = 1, rows: int = 20,
                 check_dharani: bool = True) -> dict:
    titles_raw = client.title_search(q, rows=30).get("results", [])
    titles, seen = [], set()
    for r in titles_raw:
        if r["work"] in seen:
            continue
        seen.add(r["work"])
        titles.append({"work": r["work"], "title": r.get("content", ""), "byline": r.get("byline", ""),
                       "juan": int(r.get("juan") or 1), "exact": r.get("content", "") == q})
    titles.sort(key=lambda t: (not t["exact"], len(t["title"])))
    titles = titles[:15]

    facets = [{"name": f["category_name"], "docs": f["docs"]} for f in client.category_facet(q)]
    res = client.search(q, rows=rows, start=(page - 1) * rows, category=category)
    groups: dict[str, dict] = {}
    for r in res.get("results", []):
        g = groups.setdefault(r["work"], {"work": r["work"], "title": r.get("title", ""), "byline": r.get("byline", ""),
                                          "category": r.get("category", ""), "term_hits": 0, "juans": []})
        g["juans"].append({"juan": int(r["juan"]), "term_hits": r.get("term_hits", 0)})
        g["term_hits"] += r.get("term_hits", 0)
    fulltext = list(groups.values())

    if check_dharani:
        keys = [(t["work"], t["juan"]) for t in titles] + [(g["work"], j["juan"]) for g in fulltext for j in g["juans"]]
        counts = _counts(client, keys)
        for t in titles:
            t["dharanis"] = counts[(t["work"], t["juan"])]
        for g in fulltext:
            for j in g["juans"]:
                j["dharanis"] = counts[(g["work"], j["juan"])]
            g["dharanis"] = sum(max(j["dharanis"], 0) for j in g["juans"])
    fulltext.sort(key=lambda g: (-(g.get("dharanis", 0) > 0), -g["term_hits"]))
    return {"query": q, "category": category, "page": page, "rows": rows, "num_found": res.get("num_found", 0),
            "titles": titles, "facets": facets, "fulltext": fulltext}
