"""命令列與圖形介面共用的流程：找版本、存檔、還原、人工修正、環境檢查。

這裡的函式只回傳資料、不印東西；印出或顯示由 cli.py 與 gui/ 各自負責。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Callable

SOURCE_LABEL = {"rule": "規則推測", "reference": "已知對照", "llm": "LLM 推測", "human": "人工修正"}


def client(offline: bool = False, refresh: bool = False):
    from mantra.cbeta.client import CbetaClient
    from mantra.cbeta.http import CachedHttp

    return CbetaClient(CachedHttp(offline=offline, refresh=refresh))


# ---------------------------------------------------------------------------
# 找版本
# ---------------------------------------------------------------------------

@dataclass
class VariantSearch:
    query: str
    seed: object  # variants.finder.Seed
    candidates: list  # variants.finder.Candidate
    log: list[str] = field(default_factory=list)


def find_variants(query: str, *, threshold: float = 0.5, max_fetch: int = 40, rows: int = 20,
                  offline: bool = False, progress: Callable[[str], None] | None = None) -> VariantSearch:
    """解析輸入（名稱／咒文／位置）並搜尋各版本。連線錯誤會丟出 FetchError 或 ValueError。"""
    from mantra.variants.finder import VariantFinder, resolve_seed

    cl = client(offline=offline)
    seed = resolve_seed(query, cl)
    if progress:
        progress(f"基準版本：{seed.source}　{seed.raw}")
    finder = VariantFinder(cl, rows=rows, max_fetch=max_fetch, threshold=threshold, progress=progress)
    cands = finder.find(seed)
    return VariantSearch(query, seed, cands, list(finder.log))


def save_variants(db, search: VariantSearch, chosen: set[int], name: str | None = None) -> int:
    """把候選版本存進資料庫。chosen 是要納入比較的候選序號（從 1 起算）；其餘也存，但不勾選。"""
    query, seed = search.query, search.seed
    mid = db.add_mantra(name or seed.name, [query] if query != seed.name else [], query)
    for i, c in enumerate(search.candidates, 1):
        db.upsert_work(c.work, c.title, c.byline, c.dynasty, c.vol)
        vid = db.add_version(mid, work=c.work, juan=c.juan, lb_start=c.lb_start, lb_end=c.lb_end,
                             citation=c.citation, units=c.units, score=c.score,
                             found_by="；".join(sorted(c.found_by)), selected=i in chosen)
        db.conn.execute("UPDATE versions SET text=? WHERE id=?", (c.raw, vid))
    db.conn.commit()
    return mid


def add_manual_version(db, mantra_id: int, text: str, *, label: str = "", source: str = "",
                       cbeta=None) -> int:
    """手動新增一個版本。text 可以是一段咒文（含夾注），或 CBETA 位置（如 T0251:0848c21、T1060:1:0107b25）。"""
    from mantra.segment.splitter import parse_text
    from mantra.variants.finder import LOC_RE, resolve_seed

    if db.mantra(mantra_id) is None:
        raise ValueError(f"找不到咒語 #{mantra_id}")
    text = text.strip()
    if not text:
        raise ValueError("請貼上咒文，或輸入 CBETA 位置")
    if LOC_RE.match(text.replace(" ", "")):
        seed = resolve_seed(text.replace(" ", ""), cbeta or client(), aliases={})
        units, raw = seed.units, seed.raw
        work = seed.work
        citation = source or seed.source
        juan, lb = seed.juan, seed.lb_start
        found = "手動新增（CBETA 位置）"
    else:
        units = parse_text(text).units
        raw = text
        work = (label or "自訂").strip()[:20]
        citation = source.strip() or "使用者輸入"
        juan, lb = 0, ""
        found = "手動新增（貼上咒文）"
    if not units:
        raise ValueError("這段文字裡沒有可用的漢字")
    vid = db.add_version(mantra_id, work=work, juan=juan, lb_start=lb, lb_end="", citation=citation,
                         units=units, score=0.0, found_by=found, selected=True)
    db.conn.execute("UPDATE versions SET text=? WHERE id=?", (raw, vid))
    db.log_edit("versions", vid, "added", None, raw[:200], found)
    db.conn.commit()
    return vid


def pick_versions(db, mantra_id: int, keep: set[int]) -> None:
    allv = db.versions(mantra_id, selected_only=False)
    ids = {v["id"] for v in allv}
    if not keep <= ids:
        raise ValueError(f"版本編號 {sorted(keep - ids)} 不屬於咒語 #{mantra_id}")
    for v in allv:
        db.set_selected(v["id"], v["id"] in keep)
    db.log_edit("mantras", mantra_id, "selected_versions", None, ",".join(map(str, sorted(keep))))


def rename_mantra(db, mantra_id: int, name: str) -> None:
    if db.mantra(mantra_id) is None:
        raise ValueError(f"找不到咒語 #{mantra_id}")
    db.conn.execute("UPDATE mantras SET name=? WHERE id=?", (name, mantra_id))
    db.conn.commit()


def mantra_usage(db, mantra_id: int) -> dict:
    """刪除前要讓使用者知道會一起刪掉哪些東西。"""
    q = lambda sql: db.conn.execute(sql, (mantra_id,)).fetchone()[0]
    return {
        "versions": q("SELECT COUNT(*) FROM versions WHERE mantra_id=?"),
        "sentences": q("SELECT COUNT(DISTINCT r.version_id || ':' || r.seg_idx) FROM reconstructions r "
                       "JOIN versions v ON v.id=r.version_id WHERE v.mantra_id=?"),
        "human": q("SELECT COUNT(*) FROM reconstructions r JOIN versions v ON v.id=r.version_id "
                   "WHERE v.mantra_id=? AND r.source='human'"),
        "explanations": q("SELECT COUNT(*) FROM explanations e JOIN versions v ON v.id=e.version_id "
                          "WHERE v.mantra_id=?"),
        "sheet_rows": _sheet_rows(db, mantra_id),
    }


def _sheet_rows(db, mantra_id: int) -> int:
    from mantra import sheet as sh
    sh.ensure_schema(db)
    return db.conn.execute("SELECT COUNT(*) FROM sheet_rows WHERE mantra_id=?", (mantra_id,)).fetchone()[0]


def delete_mantra(db, mantra_id: int) -> str:
    """刪除一個咒語與它的版本、分句、還原結果、人工修正、解說。回傳咒語名稱。

    經文快取（works、HTTP 快取）是各咒語共用的，不刪。
    """
    m = db.mantra(mantra_id)
    if m is None:
        raise ValueError(f"找不到咒語 #{mantra_id}")
    c = db.conn
    vids = [r[0] for r in c.execute("SELECT id FROM versions WHERE mantra_id=?", (mantra_id,))]
    marks = ",".join("?" * len(vids))
    with c:
        if vids:
            sids = [r[0] for r in c.execute(f"SELECT id FROM segments WHERE version_id IN ({marks})", vids)]
            rids = [r[0] for r in c.execute(
                f"SELECT id FROM reconstructions WHERE version_id IN ({marks})"
                + (f" OR segment_id IN ({','.join('?' * len(sids))})" if sids else ""), vids + sids)]
            if rids:
                c.execute(f"DELETE FROM analyses WHERE reconstruction_id IN ({','.join('?' * len(rids))})", rids)
                c.execute(f"DELETE FROM reconstructions WHERE id IN ({','.join('?' * len(rids))})", rids)
            if sids:
                c.execute(f"DELETE FROM human_edits WHERE target IN ('segment','segments') AND target_id IN "
                          f"({','.join('?' * len(sids))})", sids)
            c.execute(f"DELETE FROM human_edits WHERE target='versions' AND target_id IN ({marks})", vids)
            c.execute(f"DELETE FROM explanations WHERE version_id IN ({marks})", vids)
            c.execute(f"DELETE FROM segments WHERE version_id IN ({marks})", vids)
            c.execute(f"DELETE FROM versions WHERE id IN ({marks})", vids)
        c.execute("DELETE FROM human_edits WHERE target='mantras' AND target_id=?", (mantra_id,))
        from mantra import sheet as sh
        sh.ensure_schema(db)
        c.execute("DELETE FROM human_edits WHERE target='sheet_rows' AND target_id IN "
                  "(SELECT id FROM sheet_rows WHERE mantra_id=?)", (mantra_id,))
        for t in ("sheet_cols", "sheet_rows", "sheet_refs", "sheet_snapshots"):
            c.execute(f"DELETE FROM {t} WHERE mantra_id=?", (mantra_id,))
        c.execute("DELETE FROM mantras WHERE id=?", (mantra_id,))
    return m["name"]


# ---------------------------------------------------------------------------
# 還原
# ---------------------------------------------------------------------------

def word_analyses(words: list[str]) -> list[dict]:
    from mantra.morphology.analyzer import default_analyzer

    an = default_analyzer()
    out = []
    for w in words:
        a = an.best(w)
        if a is None:
            out.append({"word": w, "stem": "", "pos": "（字典查不到）", "grammar": "", "meaning": ""})
        else:
            out.append({"word": w, "stem": a.stem, "pos": a.pos, "grammar": a.grammar,
                        "meaning": a.zh or a.en[:80]})
    return out


@dataclass
class ReconstructSummary:
    mantra_name: str
    reference_id: int
    reference_name: str
    n_rows: int
    n_saved: int = 0
    llm_used: int = 0


def reconstruct_mantra(db, mantra_id: int, *, top: int = 5, use_llm: bool = False, use_reference: bool = True,
                       reference: int | None = None, max_len: int = 8,
                       on_segment: Callable | None = None, on_start: Callable | None = None) -> ReconstructSummary:
    """逐句還原並存進資料庫。

    on_start(summary)：開始前呼叫一次。
    on_segment(seg_idx, seg_id, result, parallels)：每句完成後呼叫。
    """
    from mantra.reconstruct.pipeline import reconstruct_units
    from mantra.report.html import load_alignment

    m = db.mantra(mantra_id)
    vs = db.versions(mantra_id) if m else []
    if not vs:
        raise ValueError(f"找不到咒語 #{mantra_id} 或沒有納入版本")
    vs, segs, table = load_alignment(db, mantra_id, reference, max_len)
    names = table.names
    ids = [v["id"] for v in vs]
    r = table.reference
    seg_ids = db.replace_segments(ids[r], segs[r])
    for k, v in enumerate(vs):
        if k != r:
            db.replace_segments(v["id"], segs[k])
    summary = ReconstructSummary(m["name"], ids[r], names[r], len(table.rows))
    if on_start:
        on_start(summary)
    for k, row in enumerate(table.rows):
        units = [u for u in row.cells[r].units if u is not None]
        if not units:
            continue
        parallels = [f"{names[j]}：{c.text}" for j, c in enumerate(row.cells) if j != r and c.text]
        res = reconstruct_units(units, parallels, top=max(top, 5), use_llm=use_llm, use_reference=use_reference)
        summary.llm_used += res.llm_used
        seg_idx = segs[r][k].index if k < len(segs[r]) else k + 1
        seg_id = seg_ids[k] if k < len(seg_ids) else None
        analyses = word_analyses(res.candidates[0].split) if res.candidates and res.candidates[0].split else []
        db.save_reconstructions(seg_id, ids[r], seg_idx, res.hanzi, res.candidates, analyses)
        summary.n_saved += 1
        if on_segment:
            on_segment(seg_idx, seg_id, res, parallels)
    return summary


def reconstruct_segment(db, segment_id: int, *, top: int = 5, use_llm: bool = False, use_reference: bool = True,
                        max_len: int = 8):
    """只重新還原一句（參考版本的某一句），其他句子不動。人工修正保留。

    分句若在上次還原後改過，句子對不上，會要求先整個重新還原。回傳 (seg_idx, result)。
    """
    from mantra.reconstruct.pipeline import reconstruct_units
    from mantra.report.html import load_alignment

    seg = db.segment(segment_id)
    if seg is None:
        raise ValueError("找不到這一句，可能已重新分句，請重新整理頁面")
    v = db.version(seg["version_id"])
    vs, segs, table = load_alignment(db, v["mantra_id"], None, max_len)
    ids = [x["id"] for x in vs]
    r = table.reference
    if r is None or ids[r] != v["id"]:
        raise ValueError("參考版本已經改變，請按「重新還原」把整個咒語重新還原一次")
    k = next((n for n, sg in enumerate(segs[r]) if sg.index == seg["idx"]), None)
    if k is None or k >= len(table.rows) or segs[r][k].hanzi != seg["hanzi"]:
        raise ValueError("分句在上次還原之後改過，這一句對不上了，請按「重新還原」把整個咒語重新還原一次")
    row = table.rows[k]
    units = [u for u in row.cells[r].units if u is not None]
    names = table.names
    parallels = [f"{names[j]}：{c.text}" for j, c in enumerate(row.cells) if j != r and c.text]
    res = reconstruct_units(units, parallels, top=max(top, 5), use_llm=use_llm, use_reference=use_reference)
    analyses = word_analyses(res.candidates[0].split) if res.candidates and res.candidates[0].split else []
    db.save_reconstructions(segment_id, v["id"], seg["idx"], res.hanzi, res.candidates, analyses)
    return seg["idx"], res


# ---------------------------------------------------------------------------
# 人工修正
# ---------------------------------------------------------------------------

def segment_rows(db, segment_id: int):
    seg = db.segment(segment_id)
    if seg is None:
        raise ValueError(f"找不到句子 {segment_id}（重新分句或還原後編號可能改變）")
    rows = [r for r in db.reconstructions(seg["version_id"], seg["idx"]) if r["hanzi"] == seg["hanzi"]]
    return seg, rows


def looks_ascii_translit(text: str) -> bool:
    return text.isascii() and any(c in text for c in "AIURMHzSTDN")


def edit_segment(db, segment_id: int, iast: str, note: str = "") -> tuple[str, str]:
    """新增一筆人工修正（原本的推測保留）。回傳 (原本採用的, 新的)。"""
    seg, rows = segment_rows(db, segment_id)
    current = rows[0]["iast"] if rows else ""
    new = unicodedata.normalize("NFC", " ".join(iast.split()))
    if not new:
        raise ValueError("IAST 不可空白")
    db.add_human_reconstruction(segment_id, seg["version_id"], seg["idx"], seg["hanzi"], new, note)
    db.log_edit("segment", segment_id, "iast", current, new, note)
    return current, new


def undo_edit(db, segment_id: int) -> tuple[str, str] | None:
    """撤銷最近一次人工修正。回傳 (撤銷的, 現在採用的)，沒有可撤銷的則回傳 None。"""
    seg, rows = segment_rows(db, segment_id)
    human = [r for r in rows if r["source"] == "human"]
    if not human:
        return None
    db.delete_reconstruction(human[0]["id"])
    db.log_edit("segment", segment_id, "iast", human[0]["iast"], None, "撤銷")
    rest = [r for r in rows if r["id"] != human[0]["id"]]
    return human[0]["iast"], (rest[0]["iast"] if rest else "")


# ---------------------------------------------------------------------------
# Claude 逐句解說（LLM 推測）
# ---------------------------------------------------------------------------

def explain_segment(db, segment_id: int, client=None) -> dict:
    """請 Claude 解說一句，存進資料庫並回傳解說。需要 API 金鑰；失敗時拋出 llm.LLMError。"""
    from mantra.reconstruct import llm
    from mantra.report.html import build_report

    seg = db.segment(segment_id)
    if seg is None:
        raise ValueError(f"找不到句子 {segment_id}（重新分句或還原後編號可能改變）")
    v = db.version(seg["version_id"])
    data = build_report(db, v["mantra_id"], compute_missing=False)
    view = next((x for x in data["segments"] if x.segment_id == segment_id), None)
    if view is None:
        raise ValueError("這一句已經不在目前的分句裡，請重新整理頁面")
    parallels = [f"{x['name']}：{x['text']}" for x in view.versions if not x["is_ref"] and x["text"]]
    chosen = view.chosen or {}
    detail, model = llm.explain(view.text, parallels, chosen.get("text", ""),
                                SOURCE_LABEL.get(chosen.get("source", ""), ""), client=client)
    db.add_explanation(seg["version_id"], seg["idx"], seg["hanzi"], chosen.get("text", ""), detail, model)
    return {**detail, "model": model}


# ---------------------------------------------------------------------------
# 環境檢查
# ---------------------------------------------------------------------------

def lexicon_ready() -> bool:
    from mantra.morphology.lexicon import MW_DB

    return MW_DB.exists()


def setup_lexicon(progress: Callable[[str], None] | None = None) -> int:
    from mantra.morphology.lexicon import MW_DB, MW_TXT, MW_URL, build_lexicon, download_mw

    say = progress or (lambda m: None)
    if not MW_TXT.exists():
        say(f"下載 Monier-Williams 字典（約 50 MB）：{MW_URL}")
        download_mw(MW_TXT)
    say("建立字典資料庫（約 10–60 秒）…")
    n = build_lexicon(MW_TXT, MW_DB)
    _clear_tool_caches()
    say(f"完成，共 {n:,} 筆詞條。")
    return n


def _clear_tool_caches() -> None:
    """字典安裝後，讓已載入的分析器重新讀取字典。"""
    import mantra.report.html as rh
    from mantra.morphology import analyzer, lexicon
    from mantra.reconstruct import candidates

    for fn in (lexicon.default_lexicon, analyzer.default_analyzer, candidates.default_reconstructor,
               candidates.rule_only_reconstructor, rh._tools):
        fn.cache_clear()


def check_cbeta() -> list[tuple[str, bool, str]]:
    import httpx

    from mantra.cbeta import endpoints as ep

    checks = [
        ("CBETA API 搜尋", ep.SEARCH, {"q": "揭帝揭帝", "rows": 1}),
        ("CBETA API 經目", ep.WORKS, {"work": "T0251"}),
        ("GitHub CBETA XML", f"{ep.XML_P5_RAW}/T/T08/T08n0251.xml", None),
    ]
    out = []
    with httpx.Client(headers={"User-Agent": ep.USER_AGENT}, timeout=20) as cl:
        for name, url, params in checks:
            try:
                r = cl.get(url, params=params)
                out.append((name, r.status_code == 200, f"HTTP {r.status_code}"))
            except httpx.HTTPError as e:
                out.append((name, False, type(e).__name__))
    return out
