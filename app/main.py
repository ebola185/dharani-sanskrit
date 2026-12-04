"""FastAPI 入口：python -m uvicorn app.main:app --reload"""
from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .align import project
from .cbeta import CbetaClient
from .extract import extract_dharanis
from .restore import load_curated, restore_phrase
from .translit import transliterate
from .variants import find_variants

STATIC = Path(__file__).resolve().parent.parent / "static"
app = FastAPI(title="佛經咒語梵語還原平台", version="0.1.0")
_client: CbetaClient | None = None


def get_client() -> CbetaClient:
    global _client
    if _client is None:
        _client = CbetaClient()
    return _client


def _parse_extra(extra: str | None) -> list[tuple[str, int]]:
    out = []
    for item in (extra or "").split(","):
        item = item.strip()
        if not item:
            continue
        w, _, j = item.partition(":")
        out.append((w.strip(), int(j or 1)))
    return out


@app.get("/api/search")
def search(q: str = Query(..., min_length=1), rows: int = 20, client: CbetaClient = Depends(get_client)):
    res = client.search(q, rows=rows)
    return {"num_found": res.get("num_found", 0),
            "results": [{k: r.get(k) for k in ("work", "juan", "title", "byline", "category", "term_hits", "juan_list")}
                        for r in res.get("results", [])]}


@app.get("/api/dharanis")
def dharanis(work: str, juan: int = 1, client: CbetaClient = Depends(get_client)):
    try:
        title, groups = extract_dharanis(client.juan_html(work, juan))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return {"work": work, "juan": juan, "title": title, "dharanis": [g.to_dict() for g in groups]}


@app.get("/api/variants")
def variants(work: str, juan: int = 1, index: int = 0, title_query: str | None = None, extra: str | None = None,
             limit: int = 8, client: CbetaClient = Depends(get_client)):
    return find_variants(client, work, juan, index, title_query, _parse_extra(extra), limit)


class Ref(BaseModel):
    work: str
    juan: int = 1
    index: int = 0


class CompareRequest(BaseModel):
    base: Ref
    others: list[Ref] = []


def build_comparison(client: CbetaClient, base: Ref, others: list[Ref], curated: dict | None = None) -> dict:
    title, groups = extract_dharanis(client.juan_html(base.work, base.juan))
    bd = groups[base.index]
    A = [s.text for s in bd.segments]
    versions = []
    for o in others:
        t, gs = extract_dharanis(client.juan_html(o.work, o.juan))
        B = [s.text for s in gs[o.index].segments]
        versions.append({"work": o.work, "juan": o.juan, "title": t, "aligned": project(A, B)})
    rows = []
    for i, seg in enumerate(bd.segments):
        if curated and i < len(curated["phrases"]) and curated["phrases"][i]["zh"] == seg.text:
            p = curated["phrases"][i]
            r = {"method": "curated", "confidence": p["confidence"], "iast": p["iast"], "words": p["words"],
                 "note": p.get("note", ""), "scripts": transliterate(p["iast"])}
        else:
            r = restore_phrase(seg.text, seg.notes)
        rows.append({"n": i + 1, "zh": seg.text, "notes": seg.notes, **r,
                     "versions": [{"work": v["work"], **(v["aligned"][i] or {"text": "", "missing": True})} for v in versions]})
    return {"base": {"work": base.work, "juan": base.juan, "index": base.index, "title": title},
            "versions": [{"work": v["work"], "juan": v["juan"], "title": v["title"]} for v in versions], "rows": rows}


@app.post("/api/compare")
def compare(req: CompareRequest, client: CbetaClient = Depends(get_client)):
    return build_comparison(client, req.base, req.others)


@app.get("/api/curated")
def curated_list():
    return [{"id": d["id"], "title": d["title"], "work": d["work"], "phrases": len(d["phrases"])} for d in load_curated().values()]


@app.get("/api/curated/{cid}")
def curated_one(cid: str, with_versions: bool = True, client: CbetaClient = Depends(get_client)):
    d = load_curated().get(cid)
    if not d:
        raise HTTPException(404, "找不到這部咒的校訂資料")
    base = Ref(work=d["work"], juan=d["juan"])
    others = [Ref(**p) for p in d.get("parallels", [])] if with_versions else []
    return {"meta": {k: d[k] for k in ("id", "title", "translator", "basis")}, **build_comparison(client, base, others, d)}


@app.get("/api/translit")
def translit(iast: str):
    return transliterate(iast)


@app.get("/api/restore")
def restore(text: str):
    return restore_phrase(text)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
