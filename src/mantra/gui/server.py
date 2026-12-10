"""圖形介面：在本機開一個只有自己看得到的網頁（127.0.0.1），用瀏覽器操作。

只用 Python 標準函式庫的 http.server 與已經安裝的 Jinja2，不需要另外安裝套件。
耗時的工作（搜尋版本、還原、安裝字典）在背景執行，網頁會自動更新進度。
"""

from __future__ import annotations

import json
import os
import re
import threading
import traceback
import uuid
import webbrowser
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape

from mantra import __version__, service
from mantra.db import DB

TEMPLATE_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"

EXAMPLES = ["心經咒", "六字大明咒", "往生咒", "大悲咒"]


# ---------------------------------------------------------------------------
# 背景工作
# ---------------------------------------------------------------------------

@dataclass
class Job:
    id: str
    title: str
    back: str  # 失敗或取消時回到哪一頁
    status: str = "running"  # running / done / error
    log: list[str] = field(default_factory=list)
    result_url: str = ""
    error: str = ""
    detail: str = ""
    data: object = None

    def say(self, msg: str) -> None:
        self.log.append(msg)
        del self.log[:-200]


JOBS: dict[str, Job] = {}
_JOBS_LOCK = threading.Lock()


def start_job(title: str, back: str, work: Callable[[Job], str]) -> Job:
    """work(job) 在背景執行，回傳完成後要前往的網址。"""
    job = Job(uuid.uuid4().hex[:12], title, back)
    with _JOBS_LOCK:
        JOBS[job.id] = job

    def run() -> None:
        try:
            job.result_url = work(job)
            job.status = "done"
        except Exception as e:  # noqa: BLE001 — 錯誤訊息顯示在網頁上
            job.error = friendly_error(e)
            job.detail = traceback.format_exc()
            job.status = "error"

    threading.Thread(target=run, daemon=True, name=f"job-{job.id}").start()
    return job


def friendly_error(e: Exception) -> str:
    from mantra.cbeta.http import FetchError

    msg = str(e) or type(e).__name__
    from mantra.reconstruct.llm import LLMError

    if isinstance(e, LLMError):
        return f"Claude 解說失敗：{msg}"
    if isinstance(e, FetchError) or "ConnectError" in type(e).__name__:
        return f"{msg}。連不到 CBETA：請確認網路，或到「設定」頁測試連線。"
    if isinstance(e, OSError) and not isinstance(e, FileNotFoundError):
        return f"{msg}（網路或檔案存取錯誤）"
    return msg


# ---------------------------------------------------------------------------
# 頁面
# ---------------------------------------------------------------------------

_env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=select_autoescape(["html", "j2"]),
                   trim_blocks=True, lstrip_blocks=True)
_env.globals.update(version=__version__, source_label=service.SOURCE_LABEL)
from mantra.names import short_name as _short_name  # noqa: E402
_env.filters["short"] = _short_name
_env.filters["zy_units"] = __import__("mantra.script.zhuyin", fromlist=["vertical_units"]).vertical_units


def asset_version() -> str:
    """樣式與程式檔的版本號（依修改時間）。網址帶上它，程式更新後瀏覽器就不會沿用舊的快取。"""
    stamp = max((f.stat().st_mtime_ns for f in STATIC_DIR.glob("*.*")), default=0)
    return format(stamp // 1_000_000 % 0xFFFFFFFF, "x")


_CODE_DIR = Path(__file__).resolve().parent.parent  # src/mantra


def code_stamp() -> int:
    """程式碼（.py）最新的修改時間。"""
    return max((f.stat().st_mtime_ns for f in _CODE_DIR.rglob("*.py")), default=0)


_STARTED_STAMP = code_stamp()


def code_updated() -> bool:
    """解壓縮新版覆蓋後，舊的伺服器還在跑：畫面是新的，但新功能的網址會找不到。"""
    try:
        return code_stamp() > _STARTED_STAMP
    except OSError:
        return False


def _scripts_for(text: str) -> dict:
    """工作表 IAST 格下方的轉寫：注音（逐音節，直書用）、天城體、悉曇體。失敗就略過。"""
    if not text:
        return {}
    from mantra.script import to_devanagari, to_siddham
    from mantra.script.zhuyin import zhuyin_words

    d = {}
    for key, fn in (("deva", to_devanagari), ("sidd", to_siddham), ("zy", zhuyin_words)):
        try:
            d[key] = fn(text)
        except Exception:  # noqa: BLE001 — 自由書寫的格子轉寫失敗就不顯示
            pass
    return d


def render(name: str, **ctx) -> str:
    return _env.get_template(name).render(lexicon_ready=service.lexicon_ready(), asset_v=asset_version(),
                                          code_updated=code_updated(), **ctx)


def llm_status() -> tuple[bool, str]:
    from mantra.reconstruct import llm

    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False, "沒有安裝 anthropic 套件（安裝時用 pip install -e \".[llm]\" 即可）"
    if llm.available():
        return True, "可以使用"
    return False, "尚未設定 API 金鑰"


class Redirect(Exception):
    def __init__(self, url: str) -> None:
        self.url = url


class NotFound(Exception):
    pass


def with_msg(url: str, msg: str, kind: str = "ok") -> str:
    frag = ""
    if "#" in url:
        url, frag = url.split("#", 1)
        frag = "#" + frag
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{urlencode({'msg': msg, 'kind': kind})}{frag}"


def _int(v: str | None, default: int | None = None) -> int | None:
    try:
        return int(v) if v not in (None, "") else default
    except ValueError:
        return default


def _float(v: str | None, default: float) -> float:
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default


class App:
    """路由：方法 + 路徑的正規表示式 → 處理函式。處理函式回傳 HTML 字串或丟出 Redirect。"""

    def __init__(self) -> None:
        self.routes: list[tuple[str, re.Pattern, Callable]] = []
        r = self.route
        r("GET", r"/", self.home)
        r("GET", r"/new", self.new_form)
        r("POST", r"/new", self.new_start)
        r("GET", r"/job/(\w+)", self.job_page)
        r("GET", r"/pick/(\w+)", self.pick_form)
        r("POST", r"/pick/(\w+)", self.pick_save)
        r("GET", r"/m/(\d+)", self.sheet_page)
        r("GET", r"/m/(\d+)/classic", self.mantra_page)
        r("POST", r"/m/(\d+)/sheet/op", self.sheet_op)
        r("GET", r"/m/(\d+)/sheet/grid", self.sheet_grid)
        r("POST", r"/m/(\d+)/sheet/rebuild", self.sheet_rebuild)
        r("POST", r"/m/(\d+)/sheet/restore", self.sheet_restore)
        r("GET", r"/m/(\d+)/sheet\.xlsx", self.sheet_xlsx)
        r("GET", r"/sheet/row/(\d+)", self.sheet_row_panel)
        r("GET", r"/sheet/row/(\d+)/guess", self.sheet_row_guess)
        r("POST", r"/sheet/row/(\d+)/explain", self.sheet_row_explain)
        r("POST", r"/sheet/row/(\d+)/ai", self.sheet_row_ai)
        r("POST", r"/m/(\d+)/sheet/ai", self.sheet_ai_batch)
        r("GET", r"/m/(\d+)/sheet/chat", self.sheet_chat_page)
        r("POST", r"/m/(\d+)/sheet/chat", self.sheet_chat_import)
        r("GET", r"/import", self.import_page)
        r("POST", r"/import", self.import_save)
        r("POST", r"/m/(\d+)/rename", self.mantra_rename)
        r("GET", r"/m/(\d+)/delete", self.mantra_delete_page)
        r("POST", r"/m/(\d+)/delete", self.mantra_delete)
        r("GET", r"/m/(\d+)/versions", self.versions_page)
        r("POST", r"/m/(\d+)/versions", self.mantra_versions)
        r("POST", r"/m/(\d+)/versions/add", self.mantra_version_add)
        r("POST", r"/m/(\d+)/reconstruct", self.mantra_reconstruct)
        r("GET", r"/m/(\d+)/report", self.mantra_report)
        r("GET", r"/m/(\d+)/excel", self.mantra_excel)
        r("POST", r"/seg/(\d+)/explain", self.seg_explain)
        r("POST", r"/settings/zhuyin", self.settings_zhuyin)
        r("GET", r"/settings/alphabet", self.alphabet_page)
        r("POST", r"/settings/alphabet", self.alphabet_save)
        r("GET", r"/v/(\d+)/split", self.split_form)
        r("POST", r"/v/(\d+)/split", self.split_save)
        r("POST", r"/seg/(\d+)/edit", self.seg_edit)
        r("POST", r"/seg/(\d+)/undo", self.seg_undo)
        r("POST", r"/seg/(\d+)/reconstruct", self.seg_reconstruct)
        r("GET", r"/tools", self.tools)
        r("GET", r"/settings", self.settings)
        r("POST", r"/settings/lexicon", self.settings_lexicon)
        r("POST", r"/settings/cbeta", self.settings_cbeta)
        r("POST", r"/settings/apikey", self.settings_apikey)

    def route(self, method: str, pattern: str, fn: Callable) -> None:
        self.routes.append((method, re.compile(pattern + r"/?$"), fn))

    def dispatch(self, method: str, path: str, q: dict[str, str], form: dict[str, list[str]]):
        for m, pat, fn in self.routes:
            if m == method and (mt := pat.match(path)):
                return fn(q, form, *mt.groups())
        raise NotFound(path)

    # ---- 首頁 ----------------------------------------------------------------
    def home(self, q, form):
        db = DB()
        items = []
        for m in db.mantras():
            vs = db.versions(m["id"], selected_only=False)
            n_sel = sum(1 for v in vs if v["selected"])
            n_rec = db.conn.execute(
                "SELECT COUNT(DISTINCT r.seg_idx) FROM reconstructions r JOIN versions v ON v.id=r.version_id "
                "WHERE v.mantra_id=?", (m["id"],)).fetchone()[0]
            n_human = db.conn.execute(
                "SELECT COUNT(*) FROM reconstructions r JOIN versions v ON v.id=r.version_id "
                "WHERE v.mantra_id=? AND r.source='human'", (m["id"],)).fetchone()[0]
            first = next((v for v in vs if v["selected"]), vs[0] if vs else None)
            preview = (first["text"] if first else "")[:60]
            from mantra import sheet as sh
            n_rows = 0
            if sh.has_sheet(db, m["id"]):
                n_rows = db.conn.execute("SELECT COUNT(*) FROM sheet_rows WHERE mantra_id=?", (m["id"],)).fetchone()[0]
                if not preview:
                    c1 = sh.first_col(sh.cols(db, m["id"]), "version") or sh.cols(db, m["id"])[0]
                    preview = " ".join(r.get(c1.id) for r in sh.rows(db, m["id"])[:6])[:60]
            items.append({"id": m["id"], "name": m["name"], "n_sel": n_sel, "n_all": len(vs), "n_rows": n_rows,
                          "n_rec": n_rec, "n_human": n_human, "preview": preview})
        return render("home.html", q=q, mantras=items, examples=EXAMPLES)

    # ---- 找新咒語 ------------------------------------------------------------
    def new_form(self, q, form):
        return render("new.html", q=q, examples=EXAMPLES, query=q.get("query", ""))

    def new_start(self, q, form):
        query = (form.get("query") or [""])[0].strip()
        if not query:
            raise Redirect(with_msg("/new", "請輸入咒語名稱、咒文或位置", "error"))
        threshold = _float((form.get("threshold") or [""])[0], 0.5)
        max_fetch = _int((form.get("max_fetch") or [""])[0], 40)
        offline = bool(form.get("offline"))

        def work(job: Job) -> str:
            res = service.find_variants(query, threshold=threshold, max_fetch=max_fetch, offline=offline,
                                        progress=job.say)
            for line in res.log:
                job.say("注意：" + line)
            job.data = res
            if not res.candidates:
                raise ValueError("沒有找到相似度超過門檻的版本。可以在「進階選項」調低相似度門檻再試一次。")
            return f"/pick/{job.id}"

        job = start_job(f"搜尋「{query}」的各個版本", "/new", work)
        raise Redirect(f"/job/{job.id}")

    def job_page(self, q, form, job_id):
        job = JOBS.get(job_id)
        if job is None:
            raise Redirect(with_msg("/", "這個工作已經過期（關閉程式後會清除），請重新執行", "error"))
        if q.get("format") == "json":
            return {"status": job.status, "log": job.log[-60:], "result_url": job.result_url,
                    "error": job.error}
        return render("job.html", q=q, job=job)

    def _search_of(self, job_id):
        job = JOBS.get(job_id)
        if job is None or job.status != "done" or not isinstance(job.data, service.VariantSearch):
            raise Redirect(with_msg("/new", "搜尋結果已經過期，請重新搜尋", "error"))
        return job.data

    def pick_form(self, q, form, job_id):
        res = self._search_of(job_id)
        return render("pick.html", q=q, job_id=job_id, res=res, seed=res.seed)

    def pick_save(self, q, form, job_id):
        res = self._search_of(job_id)
        chosen = {int(x) for x in form.get("pick", []) if x.isdigit()}
        if not chosen:
            raise Redirect(with_msg(f"/pick/{job_id}", "請至少勾選一個版本", "error"))
        name = (form.get("name") or [""])[0].strip() or None
        mid = service.save_variants(DB(), res, chosen, name)
        JOBS.pop(job_id, None)
        raise Redirect(with_msg(f"/m/{mid}", f"已存檔，納入 {len(chosen)} 個版本。下一步：按上方的「重新還原」（第一次是「開始還原」）更新結果。"))

    # ---- 咒語頁 --------------------------------------------------------------
    def _mantra(self, db, mid):
        m = db.mantra(int(mid))
        if m is None:
            raise NotFound(f"咒語 #{mid}")
        return m

    # ---- 工作表（主畫面）------------------------------------------------------
    def _sheet_ctx(self, db, m) -> dict:
        from mantra import sheet as sh

        cs = sh.cols(db, m["id"])
        rs = sh.rows(db, m["id"])
        iast_col = sh.first_col(cs, "iast")
        scripts = {}
        if iast_col:
            for r in rs:
                d = _scripts_for(sh.clean_iast(r.get(iast_col.id)))
                if d:
                    scripts[r.id] = d
        ai = {r.id: sh.ai_mark(r, r.get(iast_col.id)) for r in rs} if iast_col else {}
        return dict(cols=cs, rows=rs, covered=sh.covered(rs), sec_span=sh.sections(rs), scripts=scripts,
                    iast_col=iast_col, kind_label=sh.KIND_LABEL, ai_marks=ai)

    def sheet_page(self, q, form, mid):
        from mantra import sheet as sh

        db = DB()
        m = self._mantra(db, mid)
        if not sh.has_sheet(db, m["id"]):
            versions = db.versions(m["id"])
            done = versions and db.conn.execute(
                "SELECT 1 FROM reconstructions r JOIN versions v ON v.id=r.version_id WHERE v.mantra_id=? LIMIT 1",
                (m["id"],)).fetchone()
            if not done:
                return self.mantra_page(q, form, mid)  # 還沒還原：沿用原本的「開始還原」畫面
            sh.build_from_versions(db, m["id"])
        llm_ok, llm_msg = llm_status()
        running = self._job_running(m["id"])
        return render("sheet.html", q=q, m=m, n_versions=len(db.versions(m["id"], selected_only=False)),
                      n_sel=len(db.versions(m["id"])), refs=sh.refs(db, m["id"]), snaps=sh.snapshots(db, m["id"])[:10],
                      llm_ok=llm_ok, llm_msg=llm_msg, running=running, **self._sheet_ctx(db, m))

    def sheet_grid(self, q, form, mid):
        db = DB()
        m = self._mantra(db, mid)
        return render("_sheet_grid.html", m=m, **self._sheet_ctx(db, m))

    def sheet_op(self, q, form, mid):
        from mantra import sheet as sh

        db = DB()
        self._mantra(db, mid)
        try:
            op = json.loads((form.get("json") or ["{}"])[0])
            out = sh.apply_op(db, int(mid), op)
        except (sh.SheetError, ValueError) as e:
            return {"ok": False, "error": str(e)}
        if op.get("op") == "set":
            iast = sh.first_col(sh.cols(db, int(mid)), "iast")
            if iast and int(op.get("col") or 0) == iast.id:
                out["html"] = str(_env.get_template("_sheet_macros.html").module.iast_inner(
                    out.get("text", ""), _scripts_for(sh.clean_iast(out.get("text", "")))))
                r = sh.row(db, int(op.get("row") or 0))
                out["ai"] = sh.ai_mark(r, out.get("text", "")) if r else ""
        return {"ok": True, **out}

    def sheet_rebuild(self, q, form, mid):
        from mantra import sheet as sh

        db = DB()
        self._mantra(db, mid)
        if not db.versions(int(mid)):
            raise Redirect(with_msg(f"/m/{mid}", "這個咒語沒有納入任何版本，無法從版本產生", "error"))
        n = sh.build_from_versions(db, int(mid))
        raise Redirect(with_msg(f"/m/{mid}", f"已從版本重新產生工作表（{n} 列）。原本的表已備份，可在「⋯ → 備份」還原。"))

    def sheet_restore(self, q, form, mid):
        from mantra import sheet as sh

        db = DB()
        try:
            sh.restore(db, int(mid), int((form.get("snap") or ["0"])[0]))
        except ValueError as e:
            raise Redirect(with_msg(f"/m/{mid}", str(e), "error"))
        raise Redirect(with_msg(f"/m/{mid}", "已還原備份（還原前的表也另外備份了）。"))

    def sheet_xlsx(self, q, form, mid):
        from mantra import sheet as sh

        db = DB()
        m = self._mantra(db, mid)
        name = re.sub(r'[\\/:*?"<>|]', "_", _short_name(m["name"], 20)) + ".xlsx"
        return Download(sh.export_xlsx(db, m["id"]), name,
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def _sheet_row(self, db, rid):
        from mantra import sheet as sh

        r = sh.row(db, int(rid))
        if r is None:
            raise NotFound(f"第 {rid} 列")
        mid = sh.row_mantra(db, r.id)
        return r, mid, sh.cols(db, mid), sh.rows(db, mid)

    def sheet_row_panel(self, q, form, rid):
        from mantra import sheet as sh
        from mantra.report.html import _scripts, split_of, word_infos

        db = DB()
        r, mid, cs, rs = self._sheet_row(db, rid)
        no = next(i for i, x in enumerate(rs) if x.id == r.id) + 1
        cov = sh.covered(rs)
        # 被合併格蓋住的版本文字：取合併範圍最上面那一格
        def text_of(c):
            if (r.id, c.id) not in cov:
                return r.get(c.id)
            i = no - 1
            for j in range(i, -1, -1):
                if rs[j].spans.get(c.id, 1) > 1 and j + rs[j].spans[c.id] - 1 >= i:
                    return rs[j].get(c.id) + "（合併格）"
            return ""
        iast_col = sh.first_col(cs, "iast")
        raw = text_of(iast_col) if iast_col else ""
        clean = sh.clean_iast(raw)
        info = {}
        if clean:
            info = _scripts(clean)
            words, rules = split_of(clean)
            info["split"], info["rules"] = words, rules
            info["words"] = word_infos(words)
        section = next((x.section for x in reversed(rs[:no]) if x.section), "")
        edits = db.conn.execute("SELECT * FROM human_edits WHERE target='sheet_rows' AND target_id=? "
                                "ORDER BY id DESC LIMIT 12", (r.id,)).fetchall()
        colname = {f"col{c.id}": c.title for c in cs}
        llm_ok, llm_msg = llm_status()
        return render("_sheet_panel.html", r=r, mid=mid, no=no, section=section, cols=cs, iast_col=iast_col, raw=raw,
                      clean=clean, info=info, texts={c.id: text_of(c) for c in cs}, edits=edits, colname=colname,
                      llm_ok=llm_ok, llm_msg=llm_msg)

    def sheet_row_guess(self, q, form, rid):
        """用某一欄（版本）的漢字推測 IAST 候選。"""
        from mantra import sheet as sh
        from mantra.reconstruct.pipeline import reconstruct_units
        from mantra.segment.splitter import parse_text

        db = DB()
        r, mid, cs, rs = self._sheet_row(db, rid)
        cid = int(q.get("col") or 0)
        col = next((c for c in cs if c.id == cid), None)
        text = r.get(cid) if col else ""
        text = re.sub(r"[（(][^)）]*[一二三四五六七八九十百千]+[)）]", "", text or "")  # 句數夾注不參與推測
        units = [u for u in parse_text(text).units if re.match(r"[\u3400-\u9fff\U00020000-\U0002ffff]", u.char)]
        if not units:
            return render("_sheet_guess.html", r=r, col=col, cands=[], msg="這一格沒有可以推測的漢字")
        others = [f"{c.title[:12]}：{r.get(c.id)}" for c in cs if c.kind == "version" and c.id != cid
                  and r.get(c.id) not in ("", sh.DASH)]
        res = reconstruct_units(units, others, top=6, use_llm=False, use_reference=True)
        return render("_sheet_guess.html", r=r, col=col, cands=[c.to_dict() for c in res.candidates], msg="",
                      iast_col=sh.first_col(cs, "iast"))

    def sheet_row_explain(self, q, form, rid):
        from mantra import sheet as sh
        from mantra.reconstruct import llm

        db = DB()
        r, mid, cs, rs = self._sheet_row(db, rid)
        vers = [(c, r.get(c.id)) for c in cs if c.kind == "version" and r.get(c.id) not in ("", sh.DASH)]
        iast_col = sh.first_col(cs, "iast")
        if not vers:
            return {"ok": False, "error": "這一列沒有任何版本的漢字可以解說"}
        main = vers[0]
        try:
            detail, model = llm.explain(main[1], [f"{c.title[:12]}：{t}" for c, t in vers[1:]],
                                        r.get(iast_col.id) if iast_col else "", "工作表")
        except llm.LLMError as e:
            return {"ok": False, "error": str(e)}
        r.extra["explain"] = {**detail, "model": model}
        sh.apply_op(db, mid, {"op": "set_extra", "row": r.id, "extra": {"explain": r.extra["explain"]}})
        return {"ok": True}

    def sheet_row_ai(self, q, form, rid):
        """請 Claude 綜合各版本還原這一列的 IAST（結果存在這一列，按「填入」才寫進 IAST 格）。"""
        from mantra import sheet as sh
        from mantra.reconstruct import llm

        ok, msg = llm_status()
        if not ok:
            return {"ok": False, "error": msg}
        db = DB()
        r, mid, cs, rs = self._sheet_row(db, rid)
        i = next(k for k, x in enumerate(rs) if x.id == r.id)
        inp = sh.row_inputs(rs, cs, i)
        if not inp["versions"]:
            return {"ok": False, "error": "這一列沒有任何版本的漢字可以還原"}
        try:
            res, model = llm.restore_row(inp["versions"], current_iast=inp["current_iast"],
                                         translation=inp["translation"], note=inp["note"], context=inp["context"])
        except llm.LLMError as e:
            return {"ok": False, "error": str(e)}
        sh.save_ai(db, mid, r.id, res, model)
        return {"ok": True}

    def sheet_ai_batch(self, q, form, mid):
        """背景工作：請 Claude 還原多列（一個段落、IAST 空白的列、或全部）。"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        from mantra import sheet as sh
        from mantra.reconstruct import llm

        db = DB()
        m = self._mantra(db, mid)
        ok, msg = llm_status()
        if not ok:
            raise Redirect(with_msg(f"/m/{mid}", msg, "error"))
        scope = (form.get("scope") or ["empty"])[0]
        fill = bool(form.get("fill"))
        redo = bool(form.get("redo"))
        cs, rs = sh.cols(db, m["id"]), sh.rows(db, m["id"])
        iast_col = sh.first_col(cs, "iast")
        try:
            idx = sh.scope_rows(rs, cs, scope)
        except sh.SheetError as e:
            raise Redirect(with_msg(f"/m/{mid}", str(e), "error"))
        jobs = []
        for k in idx:
            if not redo and (rs[k].extra or {}).get("ai"):
                continue
            inp = sh.row_inputs(rs, cs, k)
            if inp["versions"]:
                jobs.append((k, inp))
        if not jobs:
            raise Redirect(with_msg(f"/m/{mid}", "範圍內沒有需要還原的列（沒有漢字，或已經請 Claude 還原過）。"))
        mid_i = m["id"]

        def work(job: Job) -> str:
            d = DB()
            done = failed = filled = 0
            job.say(f"共 {len(jobs)} 列，每列約 10–30 秒，同時處理 4 列。")
            with ThreadPoolExecutor(4) as ex:
                futs = {ex.submit(llm.restore_row, inp["versions"], current_iast=inp["current_iast"],
                                  translation=inp["translation"], note=inp["note"], context=inp["context"]): (k, inp)
                        for k, inp in jobs}
                for f in as_completed(futs):
                    k, inp = futs[f]
                    try:
                        res, model = f.result()
                    except llm.LLMError as e:
                        failed += 1
                        job.say(f"第 {k + 1} 列失敗：{e}")
                        continue
                    sh.save_ai(d, mid_i, inp["row_id"], res, model)
                    if fill and iast_col and not inp["current_iast"]:
                        top = res["candidates"][0]["iast"]
                        rr = sh.row(d, inp["row_id"])
                        if rr is not None and (rr.id, iast_col.id) not in sh.covered(sh.rows(d, mid_i)):
                            sh.apply_op(d, mid_i, {"op": "set", "row": rr.id, "col": iast_col.id, "text": top})
                            sh.apply_op(d, mid_i, {"op": "set_extra", "row": rr.id, "extra": {"ai_filled": top}})
                            filled += 1
                    done += 1
                    job.say(f"第 {k + 1} 列完成（{done}/{len(jobs)}）：{res['candidates'][0]['iast']}")
            note = f"Claude 已還原 {done} 列" + (f"，其中 {filled} 列空白的 IAST 已填入" if filled else "") + \
                (f"，{failed} 列失敗" if failed else "") + "。有「AI」或「≠」標記的格子可以點開右側比對。"
            return with_msg(f"/m/{mid_i}", note, "error" if failed and not done else "ok")

        job = start_job(f"請 Claude 還原「{_short_name(m['name'], 20)}」{len(jobs)} 列", f"/m/{mid}", work)
        raise Redirect(f"/job/{job.id}")

    def _chat_batches(self, db, m, scope: str, redo: bool):
        from mantra import sheet as sh

        cs, rs = sh.cols(db, m["id"]), sh.rows(db, m["id"])
        idx = [k for k in sh.scope_rows(rs, cs, scope)
               if (redo or not (rs[k].extra or {}).get("ai")) and sh.row_inputs(rs, cs, k, 0)["versions"]]
        n = sh.BATCH_SIZE
        return cs, rs, [idx[i:i + n] for i in range(0, len(idx), n)]

    def sheet_chat_page(self, q, form, mid):
        """不用 API：分批產生提示，使用者貼到 Claude 對話，再把回答貼回來。"""
        from mantra import sheet as sh

        db = DB()
        m = self._mantra(db, mid)
        scope = q.get("scope") or "empty"
        redo = q.get("redo") == "1"
        try:
            cs, rs, batches = self._chat_batches(db, m, scope, redo)
        except sh.SheetError as e:
            raise Redirect(with_msg(f"/m/{mid}", str(e), "error"))
        part = max(1, min(int(q.get("part") or 1), max(1, len(batches))))
        prompt = sh.chat_prompt(rs, cs, batches[part - 1], m["name"], (part, len(batches))) if batches else ""
        rows_of = [(b[0] + 1, b[-1] + 1) for b in batches]
        n_ai = sum(1 for r in rs if (r.extra or {}).get("ai"))
        return render("sheet_chat.html", q=q, m=m, scope=scope, redo=redo, part=part, batches=rows_of,
                      prompt=prompt, n_rows=sum(len(b) for b in batches), n_ai=n_ai)

    def sheet_chat_import(self, q, form, mid):
        from mantra import sheet as sh

        db = DB()
        m = self._mantra(db, mid)
        scope = (form.get("scope") or ["empty"])[0]
        part = int((form.get("part") or ["1"])[0] or 1)
        redo = (form.get("redo") or [""])[0] == "1"
        fill = bool(form.get("fill"))
        back = f"/m/{mid}/sheet/chat?" + urlencode({"scope": scope, "part": part, "redo": "1" if redo else ""})
        try:
            res = sh.parse_chat_reply((form.get("reply") or [""])[0])
            st = sh.apply_ai_results(db, m["id"], res, "Claude 對話（手動貼上）", fill)
        except sh.SheetError as e:
            raise Redirect(with_msg(back, str(e), "error"))
        msg = f"已匯入 {st['saved']} 列的 Claude 回答" + (f"，{st['filled']} 列空白的 IAST 已填入" if st["filled"] else "")
        if st["unknown"]:
            msg += f"；有 {len(st['unknown'])} 個編號不在這張表（已略過）"
        # 沒有勾「重新還原」時，已匯入的列會從清單消失，所以下一批還是同一個 part 編號
        nxt = part if not redo else part + 1
        try:
            _, _, batches = self._chat_batches(db, m, scope, redo)
        except sh.SheetError:
            batches = []
        if nxt <= len(batches):
            raise Redirect(with_msg(f"/m/{mid}/sheet/chat?" + urlencode(
                {"scope": scope, "part": nxt, "redo": "1" if redo else ""}), msg + "。下面是下一批。"))
        raise Redirect(with_msg(f"/m/{mid}", msg + "。這個範圍都完成了；有「AI」或「≠」標記的格子可以點開右側比對。"))

    def import_page(self, q, form):
        return render("import.html", q=q)

    def import_save(self, q, form):
        import base64

        from mantra import sheet as sh

        name = (form.get("name") or [""])[0].strip()
        b64 = (form.get("data") or [""])[0]
        fname = (form.get("filename") or [""])[0]
        if not b64:
            raise Redirect(with_msg("/import", "請選一個 Excel 檔（.xlsx）", "error"))
        try:
            data = base64.b64decode(b64.split(",", 1)[-1])
            mid, st = sh.import_xlsx(DB(), data, name or re.sub(r"\.xlsx$", "", fname) or "匯入的咒語")
        except Exception as e:  # noqa: BLE001
            raise Redirect(with_msg("/import", f"無法匯入：{e}", "error"))
        raise Redirect(with_msg(f"/m/{mid}", f"已匯入 {st['rows']} 列、{st['cols']} 欄、{st['sections']} 個段落"
                                + (f"、{st['refs']} 張參考表" if st["refs"] else "") + "。"))

    def mantra_page(self, q, form, mid):
        from mantra.report.html import DIFF_LABELS, GAP_MARK, build_report

        db = DB()
        m = self._mantra(db, mid)
        versions = self._versions_of(db, m)
        data = None
        if any(v["selected"] for v in versions):
            data = build_report(db, m["id"], compute_missing=False)
        running = next((j for j in JOBS.values() if j.status == "running" and j.back == f"/m/{m['id']}"), None)
        llm_ok, llm_msg = llm_status()
        return render("mantra.html", q=q, m=m, versions=versions, data=data, running=running,
                      llm_ok=llm_ok, llm_msg=llm_msg, diff_labels=DIFF_LABELS, gap_mark=GAP_MARK)

    def _versions_of(self, db, m) -> list[dict]:
        out = []
        for v in db.versions(m["id"], selected_only=False):
            w = db.work(v["work"])
            out.append({**dict(v), "title": w["title"] if w else "", "byline": w["byline"] if w else "",
                        "dynasty": w["dynasty"] if w else ""})
        from mantra.cbeta.client import canon_rank
        out.sort(key=lambda v: (canon_rank(v["work"]), v["id"]))
        return out

    def versions_page(self, q, form, mid):
        db = DB()
        m = self._mantra(db, mid)
        return render("versions.html", q=q, m=m, versions=self._versions_of(db, m))

    def mantra_rename(self, q, form, mid):
        name = (form.get("name") or [""])[0].strip()
        if not name:
            raise Redirect(with_msg(f"/m/{mid}", "名稱不可空白", "error"))
        service.rename_mantra(DB(), int(mid), name)
        raise Redirect(with_msg(f"/m/{mid}", f"已改名為「{name}」"))

    def _job_running(self, mid):
        return next((j for j in JOBS.values() if j.status == "running" and j.back == f"/m/{mid}"), None)

    def mantra_delete_page(self, q, form, mid):
        db = DB()
        m = self._mantra(db, mid)
        return render("delete.html", q=q, m=m, usage=service.mantra_usage(db, int(mid)),
                      running=self._job_running(mid))

    def mantra_delete(self, q, form, mid):
        if (form.get("confirm") or [""])[0] != "yes":
            raise Redirect(with_msg(f"/m/{mid}/delete", "請勾選確認後再刪除", "error"))
        if self._job_running(mid):
            raise Redirect(with_msg(f"/m/{mid}", "這個咒語還有工作在進行，等它結束後再刪除", "error"))
        db = DB()
        self._mantra(db, mid)
        name = service.delete_mantra(db, int(mid))
        raise Redirect(with_msg("/", f"已刪除「{name}」。"))

    def mantra_versions(self, q, form, mid):
        keep = {int(x) for x in form.get("keep", []) if x.isdigit()}
        if not keep:
            raise Redirect(with_msg(f"/m/{mid}/versions", "請至少勾選一個版本", "error"))
        service.pick_versions(DB(), int(mid), keep)
        raise Redirect(with_msg(f"/m/{mid}/versions",
                                f"現在納入 {len(keep)} 個版本。版本變了，建議回咒語頁按「⋯ → 重新還原」。"))

    def mantra_version_add(self, q, form, mid):
        from mantra.cbeta.http import FetchError

        f = lambda k: (form.get(k) or [""])[0]
        back = f"/m/{mid}/versions"
        try:
            vid = service.add_manual_version(DB(), int(mid), f("text"), label=f("label"), source=f("source"))
        except (ValueError, FetchError) as e:
            raise Redirect(with_msg(back + "#add", f"沒有新增：{friendly_error(e) if isinstance(e, FetchError) else e}", "error"))
        raise Redirect(with_msg(back, f"已新增版本 {vid} 並納入比較。回咒語頁按「重新還原」就會把它一起對齊、還原。"))

    def mantra_reconstruct(self, q, form, mid):
        mid = int(mid)
        use_llm = bool(form.get("llm"))
        use_reference = not form.get("rules_only")

        def work(job: Job) -> str:
            db = DB()

            def start(sm) -> None:
                job.say(f"以 {sm.reference_name} 的分句為準，共 {sm.n_rows} 句。")

            def each(seg_idx, seg_id, res, parallels) -> None:
                best = res.candidates[0] if res.candidates else None
                job.say(f"第 {seg_idx} 句 {res.hanzi} → " + (f"{best.text}（信心 {best.score:.2f}）" if best else "（沒有候選）"))

            sm = service.reconstruct_mantra(db, mid, use_llm=use_llm, use_reference=use_reference,
                                            on_segment=each, on_start=start)
            msg = f"還原完成，共 {sm.n_saved} 句。" + (f"其中 {sm.llm_used} 句用了 Claude。" if sm.llm_used else "")
            return with_msg(f"/m/{mid}", msg)

        job = start_job("分句、對齊並還原梵語", f"/m/{mid}", work)
        raise Redirect(f"/job/{job.id}")

    def mantra_report(self, q, form, mid):
        from mantra.report.html import build_report, render_report

        db = DB()
        m = self._mantra(db, mid)
        html_text = render_report(build_report(db, m["id"]), embed_fonts=True)
        if q.get("download"):
            name = re.sub(r'[\\/:*?"<>|]', "_", _short_name(m["name"], 20)) + ".html"
            return Download(html_text.encode("utf-8"), name)
        return html_text

    def mantra_excel(self, q, form, mid):
        from mantra.report.html import build_report

        try:
            from mantra.report.excel import excel_bytes
        except ImportError:
            raise ValueError("沒有安裝 openpyxl 套件。請關閉程式後重新點兩下「啟動咒語工具.bat」，它會自動補裝。")
        db = DB()
        m = self._mantra(db, mid)
        body = excel_bytes(build_report(db, m["id"]))
        name = re.sub(r'[\\/:*?"<>|]', "_", _short_name(m["name"], 20)) + ".xlsx"
        return Download(body, name, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    # ---- 手動分句 ------------------------------------------------------------
    def split_form(self, q, form, vid):
        from mantra.segment.splitter import segments_from_raw

        db = DB()
        v = db.version(int(vid))
        if v is None:
            raise NotFound(f"版本 {vid}")
        segs = segments_from_raw(v["text"], db.units(v), v["manual_splits"])
        # 哪個版本的分句決定還原的句數（參考版本）
        from mantra.report.html import load_alignment
        others, is_ref = [], False
        try:
            vs, _, table = load_alignment(db, v["mantra_id"])
            r = table.reference
            is_ref = r is not None and vs[r]["id"] == v["id"]
            others = [{"id": x["id"], "name": table.names[k], "is_ref": k == r} for k, x in enumerate(vs)]
        except Exception:  # 對齊失敗也不影響手動分句
            pass
        return render("split.html", q=q, v=v, m=db.mantra(v["mantra_id"]), is_ref=is_ref, others=others,
                      spec="|".join(s.hanzi for s in segs), segs=segs,
                      tiles=[[{"c": u.char, "n": u.notes} for u in sg.units] for sg in segs])

    def split_save(self, q, form, vid):
        from mantra.segment.splitter import resplit, segments_from_raw, units_of

        db = DB()
        v = db.version(int(vid))
        if v is None:
            raise NotFound(f"版本 {vid}")
        back = f"/v/{vid}/split"
        if form.get("clear"):
            db.set_manual_splits(v["id"], None, "清除手動分句")
            if form.get("run"):
                self.mantra_reconstruct({}, {}, v["mantra_id"])
            raise Redirect(with_msg(back, "已恢復自動分句。"))
        spec = (form.get("spec") or [""])[0].strip().replace("｜", "|")
        try:
            resplit(units_of(segments_from_raw(v["text"], db.units(v))), spec)
        except ValueError as e:
            raise Redirect(with_msg(back, f"沒有存檔：{e}", "error"))
        db.set_manual_splits(v["id"], spec, "手動分句（圖形介面）")
        if form.get("run"):
            self.mantra_reconstruct({}, {}, v["mantra_id"])  # 直接接著重新還原（會轉到進度頁）
        raise Redirect(with_msg(f"/m/{v['mantra_id']}",
                                "分句已存檔。請按上方的「重新還原」讓還原結果跟上新的分句。"))

    # ---- 人工修正 ------------------------------------------------------------
    def _seg_back(self, db, sid, form) -> str:
        seg = db.segment(int(sid))
        v = db.version(seg["version_id"]) if seg else None
        if v is None:
            raise Redirect(with_msg("/", "找不到這一句，可能已重新分句，請重新整理頁面", "error"))
        return f"/m/{v['mantra_id']}/classic#seg-{seg['idx']}"

    def seg_edit(self, q, form, sid):
        db = DB()
        back = self._seg_back(db, sid, form)
        iast = (form.get("iast") or [""])[0]
        note = (form.get("note") or [""])[0].strip()
        if not iast.strip():
            raise Redirect(with_msg(back, "IAST 不可空白", "error"))
        if service.looks_ascii_translit(" ".join(iast.split())):
            raise Redirect(with_msg(back, "看起來像 ASCII 轉寫（例如 Harvard-Kyoto）。請用含變音符號的 IAST，例：pāragate。"
                                    "可以用輸入框下方的按鈕插入特殊字母。", "error"))
        old, new = service.edit_segment(db, int(sid), iast, note)
        raise Redirect(with_msg(back, f"已存：{old or '（無）'} → {new}。原本的推測仍保留，可隨時撤銷。"))

    def seg_reconstruct(self, q, form, sid):
        db = DB()
        back = self._seg_back(db, sid, form)
        use_llm = bool(form.get("llm"))
        try:
            _, res = service.reconstruct_segment(db, int(sid), use_llm=use_llm,
                                                 use_reference=not form.get("rules_only"))
        except ValueError as e:
            raise Redirect(with_msg(back, str(e), "error"))
        best = res.candidates[0] if res.candidates else None
        human = any(r["source"] == "human" for r in db.reconstructions(db.segment(int(sid))["version_id"],
                                                                         db.segment(int(sid))["idx"]))
        msg = f"這一句已重新還原：{best.text}（信心 {best.score:.2f}）" if best else "這一句沒有找到候選"
        if res.llm_used:
            msg += "，有用 Claude 補充"
        if human:
            msg += "。你的人工修正仍然優先採用，可在下面「撤銷」改用新的推測"
        raise Redirect(with_msg(back, msg + "。"))

    def seg_undo(self, q, form, sid):
        db = DB()
        back = self._seg_back(db, sid, form)
        res = service.undo_edit(db, int(sid))
        if res is None:
            raise Redirect(with_msg(back, "這句沒有人工修正可以撤銷", "error"))
        raise Redirect(with_msg(back, f"已撤銷「{res[0]}」，現在採用：{res[1] or '（無）'}"))

    def seg_explain(self, q, form, sid):
        db = DB()
        back = self._seg_back(db, sid, form)
        ok, msg = llm_status()
        if not ok:
            raise Redirect(with_msg(back, f"沒辦法請 Claude 解說：{msg}。請到「設定」頁設定 API 金鑰。", "error"))

        def work(job: Job) -> str:
            job.say("已送出給 Claude，通常需要 20 秒到 1 分鐘…")
            service.explain_segment(DB(), int(sid))
            return with_msg(back, "Claude 解說完成（LLM 推測，請對照依據判斷）。")

        job = start_job("請 Claude 解說這一句", back.split("#")[0], work)
        raise Redirect(f"/job/{job.id}")

    # ---- 小工具 --------------------------------------------------------------
    def tools(self, q, form):
        tool = q.get("tool", "")
        text = q.get("text", "").strip()
        out: dict = {}
        error = ""
        if text:
            try:
                out = self._run_tool(tool, text)
            except Exception as e:  # noqa: BLE001
                error = friendly_error(e)
        return render("tools.html", q=q, tool=tool or "translit", text=text, out=out, error=error)

    def _run_tool(self, tool: str, text: str) -> dict:
        if tool == "translit":
            from mantra.script import TARGETS, transliterate

            res = transliterate(text, ["iast", "syllables", "zhuyin", "deva", "siddham"])
            return {"rows": [(TARGETS[k][0], k, v) for k, v in res.items()]}
        if tool == "sandhi":
            from mantra.report.html import _tools

            _, sp = _tools()
            if sp is None:
                raise ValueError("需要先在「設定」頁安裝梵語字典")
            return {"tokens": [(tok, sp.split(tok, 3)) for tok in text.split()]}
        if tool == "analyze":
            from mantra.report.html import _tools

            an, _ = _tools()
            return {"words": [(w, an.analyze(w)[:6]) for w in text.split()]}
        if tool == "hanzi":
            from mantra.reconstruct.pipeline import reconstruct_units
            from mantra.segment.splitter import parse_text, resplit, split

            if "|" in text:
                spec = "|".join("".join(u.char for u in parse_text(p).units) for p in text.split("|"))
                segs = resplit(parse_text(text.replace("|", "")).units, spec)
            else:
                segs = split(text)
            return {"segs": [(s, reconstruct_units(s.units, top=5)) for s in segs]}
        if tool == "search":
            total, hits = service.client().search(text, rows=20, contexts=True)
            return {"total": total, "hits": hits}
        raise ValueError(f"不認得的工具：{tool}")

    # ---- 設定 ----------------------------------------------------------------
    def settings(self, q, form):
        from mantra.morphology.lexicon import MW_DB
        from mantra.paths import DB_PATH

        from mantra import settings as st
        from mantra.script.zhuyin import to_zhuyin

        llm_ok, llm_msg = llm_status()
        styles = []
        for key, (name, _, desc) in st.ZHUYIN_STYLES.items():
            styles.append({"key": key, "name": name, "desc": desc,
                           "sample": to_zhuyin("gate gate pāragate bodhi svāhā", style=key)})
        return render("settings.html", q=q, llm_ok=llm_ok, llm_msg=llm_msg, mw_db=MW_DB, db_path=DB_PATH,
                      styles=styles, current_style=st.load()["zhuyin_style"])

    def settings_zhuyin(self, q, form):
        from mantra import settings as st

        style = (form.get("style") or [""])[0]
        if style not in st.ZHUYIN_STYLES:
            raise Redirect(with_msg("/settings#zhuyin", "請選一種注音寫法", "error"))
        st.save(zhuyin_style=style)
        raise Redirect(with_msg("/settings#zhuyin", f"注音改用「{st.ZHUYIN_STYLES[style][0]}」，報告與 Excel 都會跟著改。"))

    def alphabet_page(self, q, form):
        from mantra import settings as st
        from mantra.script import alphabet as ab
        from mantra.script import to_devanagari, to_siddham
        from mantra.script.zhuyin import load_map, zhuyin_words

        style = q.get("style") or st.load()["zhuyin_style"]
        if style not in st.ZHUYIN_STYLES:
            style = "standard"
        base = load_map(st.zhuyin_map_path(style))
        cur = st.zhuyin_map(style)

        def cell(letter: str) -> dict:
            table = next(t for t in st.TABLES if letter in base[t])
            form_ = ab.display_form(letter)
            return {"iast": letter, "zy": cur[table][letter], "default": base[table][letter],
                    "changed": cur[table][letter] != base[table][letter],
                    "deva": to_devanagari(form_), "sidd": to_siddham(form_), "shown": form_}

        rows = [{"key": k, "zh": zh, "sa": sa, "desc": desc,
                 "cells": {c: cell(ab.GRID[k][c]) for c, *_ in ab.COLUMNS if c in ab.GRID[k]}}
                for k, zh, sa, desc in ab.PLACES]
        extra = [{**cell(x), "desc": d} for x, d in ab.EXTRA]
        sample = q.get("sample") or "oṃ maṇipadme hūṃ　gate gate pāragate pārasaṃgate bodhi svāhā"
        return render("alphabet.html", q=q, rows=rows, extra=extra, columns=ab.COLUMNS, style=style,
                      styles=st.ZHUYIN_STYLES, current_style=st.load()["zhuyin_style"], sample=sample,
                      sample_words=zhuyin_words(sample, style=style),
                      n_changed=sum(c["changed"] for r in rows for c in r["cells"].values()) +
                      sum(c["changed"] for c in extra))

    def alphabet_save(self, q, form):
        from mantra import settings as st

        style = (form.get("style") or ["standard"])[0]
        back = f"/settings/alphabet?style={style}"
        if form.get("reset"):
            st.reset_custom_zhuyin(style)
            raise Redirect(with_msg(back, "已恢復這種寫法的內建注音。"))
        changes = {k[2:]: v[0] for k, v in form.items() if k.startswith("z_")}
        changed = st.set_custom_zhuyin(style, changes)
        msg = (f"已儲存 {len(changed)} 個字母的注音：{'、'.join(changed)}。畫面、報告和 Excel 會立刻改用新的寫法。"
               if changed else "沒有改動。")
        raise Redirect(with_msg(back, msg))

    def settings_lexicon(self, q, form):
        def work(job: Job) -> str:
            n = service.setup_lexicon(progress=job.say)
            return with_msg("/settings", f"字典安裝完成，共 {n:,} 筆詞條。")

        job = start_job("安裝 Monier-Williams 梵英字典", "/settings", work)
        raise Redirect(f"/job/{job.id}")

    def settings_cbeta(self, q, form):
        def work(job: Job) -> str:
            job.say("測試中（每項最多 20 秒）…")
            res = service.check_cbeta()
            for name, ok, detail in res:
                job.say(f"{'✓' if ok else '✗'} {name}：{detail}")
            checks = "；".join(f"{'✓' if ok else '✗'} {name}（{detail}）" for name, ok, detail in res)
            ok_all = all(ok for _, ok, _ in res)
            return with_msg("/settings", ("連線正常：" if ok_all else "有項目連不上：") + checks,
                            "ok" if ok_all else "error")

        job = start_job("測試 CBETA 連線", "/settings", work)
        raise Redirect(f"/job/{job.id}")

    def settings_apikey(self, q, form):
        key = (form.get("key") or [""])[0].strip()
        if form.get("clear"):
            os.environ.pop("ANTHROPIC_API_KEY", None)
            raise Redirect(with_msg("/settings", "已清除這次啟動設定的 API 金鑰。"))
        if not key:
            raise Redirect(with_msg("/settings", "請貼上 API 金鑰", "error"))
        os.environ["ANTHROPIC_API_KEY"] = key
        raise Redirect(with_msg("/settings", "已設定 API 金鑰（只在這次開啟期間有效，不會存到檔案）。"))


@dataclass
class Download:
    body: bytes
    filename: str
    content_type: str = "text/html; charset=utf-8"


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def make_handler(app: App, port_ref: dict):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"mantra-gui/{__version__}"

        def log_message(self, fmt, *args) -> None:  # 不在黑色視窗印每一筆請求
            pass

        def _allowed_host(self) -> bool:
            # 只接受本機網址，避免其他網站透過 DNS rebinding 存取
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _same_origin(self) -> bool:
            origin = self.headers.get("Origin")
            if not origin or origin == "null":
                return origin is None
            return urlsplit(origin).hostname in ("127.0.0.1", "localhost") and \
                urlsplit(origin).port == port_ref["port"]

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

        def _handle(self, method: str) -> None:
            if not self._allowed_host():
                return self._send(HTTPStatus.FORBIDDEN, "text/plain", "forbidden".encode())
            parts = urlsplit(self.path)
            path = parts.path
            if method == "GET" and path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if method == "GET" and path == "/favicon.ico":
                return self._send(HTTPStatus.NO_CONTENT, "text/plain", b"")
            q = {k: v[0] for k, v in parse_qs(parts.query).items()}
            form: dict[str, list[str]] = {}
            if method == "POST":
                if not self._same_origin():
                    return self._send(HTTPStatus.FORBIDDEN, "text/plain", "forbidden".encode())
                n = int(self.headers.get("Content-Length") or 0)
                form = parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True)
            try:
                out = app.dispatch(method, path, q, form)
            except Redirect as r:
                self.send_response(HTTPStatus.SEE_OTHER)
                self.send_header("Location", r.url)
                self.end_headers()
                return
            except NotFound as e:
                body = render("error.html", q={}, title="找不到這一頁", message=f"找不到：{e}", detail="")
                return self._send(HTTPStatus.NOT_FOUND, "text/html; charset=utf-8", body.encode())
            except Exception as e:  # noqa: BLE001
                body = render("error.html", q={}, title="發生錯誤", message=friendly_error(e),
                              detail=traceback.format_exc())
                return self._send(HTTPStatus.INTERNAL_SERVER_ERROR, "text/html; charset=utf-8", body.encode())
            if isinstance(out, Download):
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", out.content_type)
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(out.filename)}")
                self.send_header("Content-Length", str(len(out.body)))
                self.end_headers()
                self.wfile.write(out.body)
            elif isinstance(out, dict):
                self._send(HTTPStatus.OK, "application/json; charset=utf-8",
                           json.dumps(out, ensure_ascii=False).encode())
            else:
                self._send(HTTPStatus.OK, "text/html; charset=utf-8", out.encode("utf-8"))

        def _static(self, name: str) -> None:
            from mantra.report.html import FONT_DIR

            types = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                     ".ttf": "font/ttf"}
            for base in (STATIC_DIR, FONT_DIR):
                f = (base / name).resolve()
                if f.is_file() and base.resolve() in f.parents and f.suffix in types:
                    # 字型不會變，可以快取；樣式與程式每次都向程式確認，避免更新後還用舊檔
                    cache = "max-age=86400" if f.suffix == ".ttf" else "no-cache"
                    return self._send(HTTPStatus.OK, types[f.suffix], f.read_bytes(), cache=cache)
            self._send(HTTPStatus.NOT_FOUND, "text/plain", b"not found")

        def _send(self, status, ctype: str, body: bytes, cache: str = "no-store") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def make_server(port: int = 8765) -> ThreadingHTTPServer:
    """在 127.0.0.1 開服務；指定的埠號被占用時自動換下一個。"""
    port_ref = {"port": port}
    handler = make_handler(App(), port_ref)
    last: OSError | None = None
    for p in [port + i for i in range(20)] + [0]:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), handler)
            srv.daemon_threads = True
            port_ref["port"] = srv.server_address[1]
            return srv
        except OSError as e:
            last = e
    raise last  # type: ignore[misc]


def serve(port: int = 8765, open_browser: bool = True) -> None:
    srv = make_server(port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"咒語研究工具已啟動：{url}")
    print("用瀏覽器開啟上面的網址即可使用。要結束時，關閉這個視窗（或按 Ctrl+C）。")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("已結束。")
    finally:
        srv.server_close()


__all__ = ["serve", "make_server", "App"]
