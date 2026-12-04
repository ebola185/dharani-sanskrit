"""FastAPI 入口：python -m uvicorn app.main:app --reload"""
from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .align import project
from .cbeta import CbetaClient
from .extract import Segment, extract_dharanis, segment_text
from .search import smart_search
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
def search(q: str = Query(..., min_length=1), category: str | None = None, page: int = 1, rows: int = 20,
           check_dharani: bool = True, client: CbetaClient = Depends(get_client)):
    return smart_search(client, q, category or None, max(page, 1), min(rows, 50), check_dharani)


class SegmentRequest(BaseModel):
    text: str


@app.post("/api/segment")
def segment(req: SegmentRequest):
    """把貼上的咒文自動分段。"""
    return {"segments": [{"text": s.text, "notes": s.notes} for s in segment_text(req.text)]}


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
    work: str = ""
    juan: int = 1
    index: int = 0
    segments: list[str] | None = None  # 使用者手動調整過的分段；有值時取代自動分段
    label: str | None = None


def _segments_of(client: CbetaClient, ref: Ref) -> tuple[str, list[Segment]]:
    if ref.segments:
        return ref.label or ref.work or "自訂咒文", [Segment(text=t) for t in ref.segments if t]
    title, groups = extract_dharanis(client.juan_html(ref.work, ref.juan))
    if ref.index >= len(groups):
        raise HTTPException(404, f"{ref.work} 卷{ref.juan} 沒有第 {ref.index + 1} 部咒")
    return title, groups[ref.index].segments


class VariantRequest(BaseModel):
    base: Ref
    title_query: str | None = None
    extra: str | None = None
    limit: int = 8


@app.post("/api/variants")
def variants_post(req: VariantRequest, client: CbetaClient = Depends(get_client)):
    return find_variants(client, req.base.work, req.base.juan, req.base.index, req.title_query,
                         _parse_extra(req.extra), req.limit, base_segments=req.base.segments)


class CompareRequest(BaseModel):
    base: Ref
    others: list[Ref] = []


def build_comparison(client: CbetaClient, base: Ref, others: list[Ref], curated: dict | None = None) -> dict:
    title, base_segs = _segments_of(client, base)
    A = [s.text for s in base_segs]
    versions = []
    for o in others:
        t, segs = _segments_of(client, o)
        B = [s.text for s in segs]
        versions.append({"work": o.work or o.label or "自訂", "juan": o.juan, "title": t, "aligned": project(A, B)})
    rows = []
    for i, seg in enumerate(base_segs):
        if curated and i < len(curated["phrases"]) and curated["phrases"][i]["zh"] == seg.text:
            p = curated["phrases"][i]
            r = {"method": "curated", "confidence": p["confidence"], "iast": p["iast"], "words": p["words"],
                 "note": p.get("note", ""), "scripts": transliterate(p["iast"])}
        else:
            r = restore_phrase(seg.text, seg.notes)
        rows.append({"n": i + 1, "zh": seg.text, "notes": seg.notes, "gloss": seg.gloss, **r,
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
