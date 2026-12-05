"""每個咒語一份 HTML 報告（單一檔案，可離線開啟）。

內容：頁首摘要與版本清單 → 每句一個區塊（版本對照、夾注、IAST 與信心、其他候選、
連音拆解、詞法、注音、天城體、悉曇體、出處）→ 頁尾參考資料與授權聲明。

悉曇體、天城體字型（Noto Sans Siddham / Devanagari，SIL OFL 1.1）預設以 base64 內嵌，
沒有網路也能正確顯示；`embed_fonts=False` 時改連 Google Fonts。
"""

from __future__ import annotations

import base64
import datetime as dt
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from mantra.paths import DATA_DIR
from mantra.segment.aligner import DIFF_LABELS, SAME, AlignmentTable, build_table
from mantra.segment.render import GAP_MARK

TEMPLATE_DIR = Path(__file__).parent / "templates"
FONT_DIR = DATA_DIR / "fonts"
FONTS = {"Noto Sans Siddham": "NotoSansSiddham-Regular.ttf",
         "Noto Sans Devanagari": "NotoSansDevanagari-Regular.ttf"}
SOURCE_LABEL = {"rule": "規則推測", "reference": "已知對照", "llm": "LLM 推測", "human": "人工修正"}


@dataclass
class WordInfo:
    word: str
    readings: list[dict] = field(default_factory=list)  # 前幾種解析


@dataclass
class SegmentView:
    index: int
    segment_id: int | None
    label: str
    hanzi: str
    text: str
    notes: list[str]
    versions: list[dict]  # [{name, html, is_ref}]
    chosen: dict | None  # 採用的候選
    others: list[dict]
    split: list[str]
    split_rules: list[str]
    words: list[WordInfo]
    zhuyin: str = ""
    zhuyin_words: list = field(default_factory=list)  # 直書用：[[(IAST 音節, 注音), …], …]
    deva: str = ""
    siddham: str = ""
    citation: str = ""
    computed_now: bool = False  # 資料庫沒有存，報告產生時現算
    explanation: dict | None = None  # Claude 逐句解說（LLM 推測）


def _font_css(embed: bool) -> str:
    if not embed:
        return ("@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+Siddham"
                "&family=Noto+Sans+Devanagari&display=swap');")
    out = []
    for family, fname in FONTS.items():
        p = FONT_DIR / fname
        if p.exists():
            b64 = base64.b64encode(p.read_bytes()).decode()
            out.append(f"@font-face{{font-family:'{family}';src:url(data:font/ttf;base64,{b64}) format('truetype');}}")
    return "\n".join(out)


def _cell_html(cell) -> str:
    import html as h

    parts = []
    for u, d in zip(cell.units, cell.diffs):
        if u is None and d == SAME:
            continue
        s = GAP_MARK if u is None else h.escape(u.text)
        parts.append(s if d == SAME else f"<span class='{d}' title='{DIFF_LABELS[d]}'>{s}</span>")
    out = "".join(parts) or "—"
    if cell.flags:
        out += " <span class='order' title='順序不同'>↕</span>"
    return out


def _cbeta_cite(vol: str, work: str, lb: str) -> str:
    if not lb:
        return ""
    num = work.lstrip("T").lstrip("0") or work
    page = lb[:4].lstrip("0") or "0"
    return f"CBETA {vol or work[:1]}, no. {num}, p. {page}{lb[4]}{lb[5:].lstrip('0') or '0'}"


@lru_cache(maxsize=1)
def _tools():
    from mantra.morphology.analyzer import default_analyzer
    from mantra.sandhi.splitter import SandhiSplitter

    an = default_analyzer()
    return an, (SandhiSplitter(an) if an.lex else None)


def word_infos(words: list[str], per_word: int = 3) -> list[WordInfo]:
    an, _ = _tools()
    out = []
    for w in words:
        rs = an.analyze(w)[:per_word]
        out.append(WordInfo(w, [a.to_dict() for a in rs]))
    return out


def split_of(iast: str) -> tuple[list[str], list[str]]:
    _, sp = _tools()
    if sp is None:
        return iast.split(), []
    words, rules = [], []
    for tok in iast.split():
        res = sp.split(tok, top=1)
        if res:
            words += res[0].fine or res[0].words
            rules += res[0].rules + res[0].fine_rules
        else:
            words.append(tok)
    return words, rules


def _scripts(iast: str) -> dict[str, str]:
    from mantra.script import to_devanagari, to_siddham, to_zhuyin

    out = {}
    for key, fn in (("zhuyin", to_zhuyin), ("deva", to_devanagari), ("siddham", to_siddham)):
        try:
            out[key] = fn(iast)
        except Exception as e:  # noqa: BLE001 — 報告中顯示轉寫失敗的原因即可
            out[key] = f"（無法轉寫：{e}）"
    from mantra.script.zhuyin import zhuyin_words

    try:
        out["zhuyin_words"] = zhuyin_words(iast)
    except Exception:  # noqa: BLE001 — 無法逐音節轉寫時，只顯示橫排文字
        out["zhuyin_words"] = []
    return out


def load_alignment(db, mantra_id: int, reference: int | None = None, max_len: int = 8):
    """回傳 (versions, segments, table)。分句、參考版本的選法與 align／reconstruct 相同。"""
    from mantra.segment.splitter import segments_from_raw

    vs = db.versions(mantra_id)
    segs = [segments_from_raw(v["text"], db.units(v), v["manual_splits"], max_len=max_len) for v in vs]
    names = [v["work"] if [x["work"] for x in vs].count(v["work"]) == 1 else f"{v['work']}#{v['id']}" for v in vs]
    ids = [v["id"] for v in vs]
    ref_idx = ids.index(reference) if reference in ids else next(
        (k for k, v in enumerate(vs) if "種子" in (v["found_by"] or "")), None)
    table = build_table(names, segs, reference=ref_idx)
    return vs, segs, table


def build_report(db, mantra_id: int, *, reference: int | None = None, compute_missing: bool = True,
                 max_len: int = 8) -> dict:
    m = db.mantra(mantra_id)
    if m is None:
        raise ValueError(f"找不到咒語 #{mantra_id}")
    vs, segs, table = load_alignment(db, mantra_id, reference, max_len)
    if not vs:
        raise ValueError("這個咒語沒有納入任何版本")
    r = table.reference
    ref_v = vs[r]
    # 資料庫裡的分句與目前的分句不同（或還沒存過）時才更新，避免句子編號一直變動
    current = [(s.index, s.hanzi) for s in segs[r]]
    if [(x["idx"], x["hanzi"]) for x in db.segments(ref_v["id"])] != current:
        db.replace_segments(ref_v["id"], segs[r])
    seg_rows = {s["idx"]: s for s in db.segments(ref_v["id"])}
    work_rows = {v["work"]: db.work(v["work"]) for v in vs}
    views: list[SegmentView] = []
    sources_used: set[str] = set()
    for k, row in enumerate(table.rows):
        seg = segs[r][k] if k < len(segs[r]) else None
        units = [u for u in row.cells[r].units if u is not None]
        if not units:
            continue
        idx = seg.index if seg else k + 1
        hanzi = "".join(u.char for u in units)
        stored = [x for x in db.reconstructions(ref_v["id"], idx) if x["hanzi"] == hanzi]
        cands = []
        for x in stored:
            d = json.loads(x["detail"]) if x["detail"] else {"text": x["iast"], "score": x["score"],
                                                              "source": x["source"], "rationale": x["rationale"] or ""}
            if x["source"] == "human":
                d.update(text=x["iast"], score=1.0, source="human",
                         rationale=x["rationale"] or "人工修正")
            cands.append(d)
        computed = False
        if not cands and compute_missing:
            from mantra.reconstruct.pipeline import reconstruct_units

            res = reconstruct_units(units, top=5)
            cands = [c.to_dict() for c in res.candidates]
            computed = True
        chosen = cands[0] if cands else None
        if chosen:
            sources_used.add(chosen["source"])
            if not chosen.get("split") or chosen["source"] == "human":
                chosen["split"], chosen["split_rules"] = split_of(chosen["text"])
        versions = [{"name": table.names[j], "html": _cell_html(c), "is_ref": j == r, "text": c.text}
                    for j, c in enumerate(row.cells)]
        wr = work_rows.get(ref_v["work"])
        cite = _cbeta_cite(wr["vol"] if wr else "", ref_v["work"], seg.lb if seg else "")
        notes = [n for u in units for n in u.notes]
        view = SegmentView(
            index=idx, segment_id=seg_rows[idx]["id"] if idx in seg_rows else None,
            label=row.label, hanzi=hanzi, text="".join(u.text for u in units), notes=notes,
            versions=versions, chosen=chosen, others=cands[1:5],
            split=chosen.get("split", []) if chosen else [],
            split_rules=chosen.get("split_rules", []) if chosen else [],
            words=word_infos(chosen.get("split") or chosen["text"].split()) if chosen else [],
            citation=cite or ref_v["citation"], computed_now=computed,
            explanation=db.explanation(ref_v["id"], idx, hanzi))
        if chosen:
            for key, val in _scripts(chosen["text"]).items():
                setattr(view, key, val)
        views.append(view)

    from mantra.reconstruct.reference import load_references

    refs = [ref for ref in load_references()
            if any(c.chosen and c.chosen["source"] == "reference" and ref.name in c.chosen["rationale"]
                   for c in views)]
    version_list = []
    for j, v in enumerate(vs):
        w = work_rows.get(v["work"])
        version_list.append({"id": v["id"], "name": table.names[j], "title": w["title"] if w else "",
                             "byline": w["byline"] if w else "", "dynasty": w["dynasty"] if w else "",
                             "citation": v["citation"], "is_ref": j == r, "text": v["text"]})
    stats = {s: sum(1 for c in views if c.chosen and c.chosen["source"] == s) for s in SOURCE_LABEL}
    return {
        "mantra": dict(m), "aliases": json.loads(m["aliases"] or "[]"), "versions": version_list,
        "segments": views, "stats": stats, "references": refs, "source_label": SOURCE_LABEL,
        "diff_labels": DIFF_LABELS, "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "full_iast": " ".join(c.chosen["text"] for c in views if c.chosen),
        "any_computed": any(c.computed_now for c in views), "gap_mark": GAP_MARK,
    }


def render_report(data: dict, embed_fonts: bool = True) -> str:
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=select_autoescape(["html", "j2"]),
                      trim_blocks=True, lstrip_blocks=True)
    from mantra.script.zhuyin import vertical_units

    env.filters["zy_units"] = vertical_units
    from mantra.names import short_name
    env.filters["short"] = short_name
    tpl = env.get_template("report.html.j2")
    return tpl.render(font_css=_font_css(embed_fonts), **data)


def write_report(db, mantra_id: int, out: Path, *, embed_fonts: bool = True, **kw) -> Path:
    html = render_report(build_report(db, mantra_id, **kw), embed_fonts=embed_fonts)
    out = Path(out)
    out.write_text(html, encoding="utf-8")
    return out
