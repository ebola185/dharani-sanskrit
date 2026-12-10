"""工作表：仿照使用者自己用 Excel 整理咒語的方式。

一個咒語一張表：列＝句子，欄＝各版本（並排）＋ IAST ＋簡譯＋註解＋其他自訂欄。
每一格都可以自由修改；某版本的一段文字可以跨好幾列（合併儲存格）；
左邊可以分段落（例如「禮敬諸佛菩薩」）。工作表一旦建立就是使用者自己的資料，
程式的推測只在右側面板提供參考，按一下才會填進格子。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

SCHEMA = """
CREATE TABLE IF NOT EXISTS sheet_cols (
    id INTEGER PRIMARY KEY, mantra_id INTEGER NOT NULL, pos INTEGER,
    kind TEXT,              -- version / iast / tr / note / custom
    title TEXT, version_id INTEGER, width INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sheet_rows (
    id INTEGER PRIMARY KEY, mantra_id INTEGER NOT NULL, pos INTEGER,
    section TEXT DEFAULT '',  -- 段落名稱：從這一列開始，直到下一個段落
    cells TEXT DEFAULT '{}',  -- JSON：{欄 id: 文字}
    spans TEXT DEFAULT '{}',  -- JSON：{欄 id: 往下合併幾列（含自己）}
    extra TEXT DEFAULT '{}',  -- JSON：Claude 解說等
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS sheet_refs (
    id INTEGER PRIMARY KEY, mantra_id INTEGER NOT NULL, pos INTEGER, title TEXT,
    data TEXT                 -- JSON：二維陣列
);
CREATE TABLE IF NOT EXISTS sheet_snapshots (
    id INTEGER PRIMARY KEY, mantra_id INTEGER NOT NULL, note TEXT, data TEXT, created_at REAL
);
"""

KIND_LABEL = {"version": "版本", "iast": "IAST", "tr": "簡譯", "note": "註解", "custom": "自訂"}
DASH = "-"


def ensure_schema(db) -> None:
    db.conn.executescript(SCHEMA)


@dataclass
class Col:
    id: int
    pos: int
    kind: str
    title: str
    version_id: int | None = None
    width: int = 0
    hidden: bool = False


@dataclass
class Row:
    id: int
    pos: int
    section: str
    cells: dict[int, str]
    spans: dict[int, int]
    extra: dict = field(default_factory=dict)

    def get(self, col_id: int) -> str:
        return self.cells.get(col_id, "")


# ---------------------------------------------------------------------------
# 讀取
# ---------------------------------------------------------------------------

def has_sheet(db, mid: int) -> bool:
    ensure_schema(db)
    return db.conn.execute("SELECT 1 FROM sheet_cols WHERE mantra_id=? LIMIT 1", (mid,)).fetchone() is not None


def cols(db, mid: int) -> list[Col]:
    ensure_schema(db)
    return [Col(r["id"], r["pos"], r["kind"], r["title"], r["version_id"], r["width"] or 0, bool(r["hidden"]))
            for r in db.conn.execute("SELECT * FROM sheet_cols WHERE mantra_id=? ORDER BY pos, id", (mid,))]


def _row(r) -> Row:
    return Row(r["id"], r["pos"], r["section"] or "",
               {int(k): v for k, v in json.loads(r["cells"] or "{}").items()},
               {int(k): int(v) for k, v in json.loads(r["spans"] or "{}").items()},
               json.loads(r["extra"] or "{}"))


def rows(db, mid: int) -> list[Row]:
    ensure_schema(db)
    return [_row(r) for r in db.conn.execute("SELECT * FROM sheet_rows WHERE mantra_id=? ORDER BY pos, id", (mid,))]


def row(db, rid: int) -> Row | None:
    r = db.conn.execute("SELECT * FROM sheet_rows WHERE id=?", (rid,)).fetchone()
    return _row(r) if r else None


def row_mantra(db, rid: int) -> int | None:
    r = db.conn.execute("SELECT mantra_id FROM sheet_rows WHERE id=?", (rid,)).fetchone()
    return r[0] if r else None


def refs(db, mid: int) -> list[dict]:
    ensure_schema(db)
    return [{"id": r["id"], "title": r["title"], "data": json.loads(r["data"] or "[]")}
            for r in db.conn.execute("SELECT * FROM sheet_refs WHERE mantra_id=? ORDER BY pos, id", (mid,))]


def first_col(cs: list[Col], kind: str) -> Col | None:
    return next((c for c in cs if c.kind == kind), None)


def covered(rs: list[Row]) -> set[tuple[int, int]]:
    """被上方合併儲存格蓋住的 (列 id, 欄 id)。"""
    out = set()
    for i, r in enumerate(rs):
        for cid, n in r.spans.items():
            for k in range(1, max(1, n)):
                if i + k < len(rs):
                    out.add((rs[i + k].id, cid))
    return out


def sections(rs: list[Row]) -> dict[int, int]:
    """段落欄的 rowspan：{段落起始列 id: 跨幾列}。"""
    out, start = {}, None
    for i, r in enumerate(rs):
        if r.section or start is None:
            start = r.id
            out[start] = 0
        out[start] += 1
    return out


# ---------------------------------------------------------------------------
# 寫入
# ---------------------------------------------------------------------------

def _save_row(db, r: Row) -> None:
    db.conn.execute(
        "UPDATE sheet_rows SET section=?, cells=?, spans=?, extra=?, updated_at=? WHERE id=?",
        (r.section, json.dumps({str(k): v for k, v in r.cells.items() if v != ""}, ensure_ascii=False),
         json.dumps({str(k): v for k, v in r.spans.items() if v > 1}),
         json.dumps(r.extra, ensure_ascii=False), time.time(), r.id))


def _renumber(db, mid: int) -> None:
    ids = [r[0] for r in db.conn.execute("SELECT id FROM sheet_rows WHERE mantra_id=? ORDER BY pos, id", (mid,))]
    db.conn.executemany("UPDATE sheet_rows SET pos=? WHERE id=?", [(i, rid) for i, rid in enumerate(ids)])


def add_col(db, mid: int, kind: str, title: str, *, version_id: int | None = None, after: int | None = None) -> int:
    ensure_schema(db)
    cs = cols(db, mid)
    if after is not None and any(c.id == after for c in cs):
        pos = next(c.pos for c in cs if c.id == after) + 1
        db.conn.execute("UPDATE sheet_cols SET pos=pos+1 WHERE mantra_id=? AND pos>=?", (mid, pos))
    else:
        pos = (max((c.pos for c in cs), default=-1) + 1)
    cur = db.conn.execute("INSERT INTO sheet_cols (mantra_id, pos, kind, title, version_id) VALUES (?,?,?,?,?)",
                          (mid, pos, kind, title, version_id))
    db.conn.commit()
    return cur.lastrowid


def add_row(db, mid: int, cells: dict[int, str] | None = None, section: str = "", pos: int | None = None,
            spans: dict[int, int] | None = None) -> int:
    if pos is None:
        pos = (db.conn.execute("SELECT COALESCE(MAX(pos), -1) FROM sheet_rows WHERE mantra_id=?", (mid,)).fetchone()[0] + 1)
    cur = db.conn.execute(
        "INSERT INTO sheet_rows (mantra_id, pos, section, cells, spans, extra, updated_at) VALUES (?,?,?,?,?,?,?)",
        (mid, pos, section, json.dumps({str(k): v for k, v in (cells or {}).items() if v}, ensure_ascii=False),
         json.dumps({str(k): v for k, v in (spans or {}).items() if v > 1}), "{}", time.time()))
    return cur.lastrowid


def clear(db, mid: int) -> None:
    ensure_schema(db)
    for t in ("sheet_cols", "sheet_rows", "sheet_refs"):
        db.conn.execute(f"DELETE FROM {t} WHERE mantra_id=?", (mid,))
    db.conn.commit()


def snapshot(db, mid: int, note: str) -> int:
    """整張表存一份備份（重新產生或匯入前）。"""
    data = {"cols": [c.__dict__ for c in cols(db, mid)],
            "rows": [{"section": r.section, "cells": {str(k): v for k, v in r.cells.items()},
                      "spans": {str(k): v for k, v in r.spans.items()}, "extra": r.extra} for r in rows(db, mid)],
            "refs": refs(db, mid)}
    cur = db.conn.execute("INSERT INTO sheet_snapshots (mantra_id, note, data, created_at) VALUES (?,?,?,?)",
                          (mid, note, json.dumps(data, ensure_ascii=False), time.time()))
    db.conn.commit()
    return cur.lastrowid


def snapshots(db, mid: int) -> list[dict]:
    ensure_schema(db)
    return [dict(id=r["id"], note=r["note"], created_at=r["created_at"])
            for r in db.conn.execute("SELECT id, note, created_at FROM sheet_snapshots WHERE mantra_id=? "
                                     "AND note NOT LIKE 'undo:%' ORDER BY id DESC", (mid,))]


def restore(db, mid: int, snap_id: int) -> None:
    r = db.conn.execute("SELECT data FROM sheet_snapshots WHERE id=? AND mantra_id=?", (snap_id, mid)).fetchone()
    if r is None:
        raise ValueError("找不到這份備份")
    data = json.loads(r[0])
    snapshot(db, mid, "還原備份前的自動備份")
    clear(db, mid)
    idmap = {}
    for c in data["cols"]:
        new = add_col(db, mid, c["kind"], c["title"], version_id=c.get("version_id"))
        db.conn.execute("UPDATE sheet_cols SET width=?, hidden=? WHERE id=?", (c.get("width", 0), int(c.get("hidden", 0)), new))
        idmap[str(c["id"])] = new
    for r in data["rows"]:
        rid = add_row(db, mid, {idmap[k]: v for k, v in r["cells"].items() if k in idmap}, r["section"],
                      spans={idmap[k]: v for k, v in r["spans"].items() if k in idmap})
        if r.get("extra"):
            db.conn.execute("UPDATE sheet_rows SET extra=? WHERE id=?", (json.dumps(r["extra"], ensure_ascii=False), rid))
    for i, ref in enumerate(data.get("refs", [])):
        add_ref(db, mid, ref["title"], ref["data"], i)
    db.conn.commit()


def add_ref(db, mid: int, title: str, data: list[list], pos: int = 0) -> None:
    db.conn.execute("INSERT INTO sheet_refs (mantra_id, pos, title, data) VALUES (?,?,?,?)",
                    (mid, pos, title, json.dumps(data, ensure_ascii=False)))


# ---------------------------------------------------------------------------
# 編輯操作（圖形介面送來的動作）
# ---------------------------------------------------------------------------

class SheetError(ValueError):
    pass


UNDO_KEEP = 40
_NO_UNDO = {"set", "width", "set_extra", "undo"}


def _undo_point(db, mid: int, label: str) -> int:
    """結構性修改前，存一份「保留原 id」的復原點，讓 Ctrl+Z 可以整個退回。"""
    data = {"cols": [c.__dict__ for c in cols(db, mid)],
            "rows": [dict(id=r.id, pos=r.pos, section=r.section,
                          cells={str(k): v for k, v in r.cells.items()},
                          spans={str(k): v for k, v in r.spans.items()}, extra=r.extra) for r in rows(db, mid)]}
    cur = db.conn.execute("INSERT INTO sheet_snapshots (mantra_id, note, data, created_at) VALUES (?,?,?,?)",
                          (mid, "undo:" + label, json.dumps(data, ensure_ascii=False), time.time()))
    old = [r[0] for r in db.conn.execute(
        "SELECT id FROM sheet_snapshots WHERE mantra_id=? AND note LIKE 'undo:%' ORDER BY id DESC", (mid,))][UNDO_KEEP:]
    db.conn.executemany("DELETE FROM sheet_snapshots WHERE id=?", [(i,) for i in old])
    return cur.lastrowid


def _undo_to(db, mid: int, snap_id: int) -> None:
    r = db.conn.execute("SELECT data FROM sheet_snapshots WHERE id=? AND mantra_id=? AND note LIKE 'undo:%'",
                        (snap_id, mid)).fetchone()
    if r is None:
        raise SheetError("這個動作已經無法復原（可能已過太久）")
    data = json.loads(r[0])
    db.conn.execute("DELETE FROM sheet_cols WHERE mantra_id=?", (mid,))
    db.conn.execute("DELETE FROM sheet_rows WHERE mantra_id=?", (mid,))
    for c in data["cols"]:
        db.conn.execute("INSERT INTO sheet_cols (id, mantra_id, pos, kind, title, version_id, width, hidden) "
                        "VALUES (?,?,?,?,?,?,?,?)", (c["id"], mid, c["pos"], c["kind"], c["title"],
                                                     c.get("version_id"), c.get("width", 0), int(c.get("hidden", 0))))
    for x in data["rows"]:
        db.conn.execute("INSERT INTO sheet_rows (id, mantra_id, pos, section, cells, spans, extra, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (x["id"], mid, x["pos"], x["section"], json.dumps(x["cells"], ensure_ascii=False),
                         json.dumps(x["spans"]), json.dumps(x.get("extra") or {}, ensure_ascii=False), time.time()))
    db.conn.execute("DELETE FROM sheet_snapshots WHERE mantra_id=? AND id>=? AND note LIKE 'undo:%'", (mid, snap_id))
    db.log_edit("sheet_rows", 0, "undo", None, str(snap_id), "工作表復原")
    db.conn.commit()


def apply_op(db, mid: int, op: dict) -> dict:
    """執行一個編輯動作；結構性動作會先存復原點，回傳值帶 "undo"。"""
    kind = op.get("op")
    if kind == "undo":
        _undo_to(db, mid, int(op.get("snap") or 0))
        return {"reload": True}
    snap = None if kind in _NO_UNDO else _undo_point(db, mid, str(kind))
    try:
        res = _apply_op(db, mid, op)
    except Exception:
        if snap:
            db.conn.execute("DELETE FROM sheet_snapshots WHERE id=?", (snap,))
            db.conn.commit()
        raise
    if snap:
        res["undo"] = snap
    return res


def _apply_op(db, mid: int, op: dict) -> dict:
    """執行一個編輯動作。回傳 {"reload": bool, ...}。所有修改都記在 human_edits。"""
    kind = op.get("op")
    rs = rows(db, mid)
    by_id = {r.id: r for r in rs}
    cs = cols(db, mid)
    col_ids = {c.id for c in cs}

    def need_row(key="row") -> Row:
        r = by_id.get(int(op.get(key) or 0))
        if r is None:
            raise SheetError("找不到這一列，請重新整理頁面")
        return r

    def need_col(key="col") -> int:
        c = int(op.get(key) or 0)
        if c not in col_ids:
            raise SheetError("找不到這一欄，請重新整理頁面")
        return c

    if kind == "set":
        r, c = need_row(), need_col()
        text = str(op.get("text", "")).replace("\r\n", "\n").strip()
        old = r.get(c)
        if old == text:
            return {"reload": False}
        r.cells[c] = text
        _save_row(db, r)
        db.log_edit("sheet_rows", r.id, f"col{c}", old, text, "工作表")
        db.conn.commit()
        return {"reload": False, "text": text}
    if kind == "section":
        r = need_row()
        old, r.section = r.section, str(op.get("text", "")).strip()
        _save_row(db, r)
        db.log_edit("sheet_rows", r.id, "section", old, r.section, "工作表")
    elif kind in ("insert_above", "insert_below"):
        r = need_row()
        i = rs.index(r)
        pos = r.pos if kind == "insert_above" else r.pos + 1
        db.conn.execute("UPDATE sheet_rows SET pos=pos+1 WHERE mantra_id=? AND pos>=?", (mid, pos))
        new = add_row(db, mid, pos=pos)
        # 插在合併儲存格中間時，讓合併範圍跟著變長
        p = i if kind == "insert_above" else i + 1
        for j in range(0, p):
            up = rs[j]
            changed = False
            for cid, n in list(up.spans.items()):
                if j + n - 1 >= p:
                    up.spans[cid] = n + 1
                    changed = True
            if changed:
                _save_row(db, up)
        _renumber(db, mid)
        db.log_edit("sheet_rows", new, "insert", None, None, "工作表")
    elif kind == "delete_row":
        r = need_row()
        if len(rs) <= 1:
            raise SheetError("至少要留一列")
        i = rs.index(r)
        # 被刪的列若是合併的起點，把合併範圍交給下一列；若在合併範圍中，範圍縮短
        for cid, n in r.spans.items():
            if n > 1 and i + 1 < len(rs):
                nxt = rs[i + 1]
                nxt.spans[cid] = n - 1
                if r.get(cid) and not nxt.get(cid):
                    nxt.cells[cid] = r.get(cid)
                _save_row(db, nxt)
        for j in range(0, i):
            up = rs[j]
            for cid, n in list(up.spans.items()):
                if j + n - 1 >= i:
                    up.spans[cid] = n - 1
                    _save_row(db, up)
        if r.section and i + 1 < len(rs) and not rs[i + 1].section:
            rs[i + 1].section = r.section
            _save_row(db, rs[i + 1])
        db.log_edit("sheet_rows", r.id, "delete", json.dumps({"cells": r.cells, "section": r.section},
                                                               ensure_ascii=False), None, "工作表")
        db.conn.execute("DELETE FROM sheet_rows WHERE id=?", (r.id,))
        _renumber(db, mid)
    elif kind == "merge_down":
        r, c = need_row(), need_col()
        i = rs.index(r)
        n = max(1, r.spans.get(c, 1))
        if i + n >= len(rs):
            raise SheetError("下面已經沒有列可以合併")
        below = rs[i + n]
        if (below.id, c) in covered(rs):
            raise SheetError("下面那一格已經在別的合併範圍裡")
        add = below.get(c)
        if add and add != DASH:
            r.cells[c] = (r.get(c) + " " + add).strip() if r.get(c) not in ("", DASH) else add
        below.cells.pop(c, None)
        r.spans[c] = n + max(1, below.spans.pop(c, 1))
        _save_row(db, below)
        _save_row(db, r)
        db.log_edit("sheet_rows", r.id, f"merge{c}", None, str(r.spans[c]), "工作表")
    elif kind == "unmerge":
        r, c = need_row(), need_col()
        if r.spans.get(c, 1) <= 1:
            raise SheetError("這一格沒有合併")
        r.spans.pop(c)
        _save_row(db, r)
        db.log_edit("sheet_rows", r.id, f"unmerge{c}", None, None, "工作表")
    elif kind == "merge_rows":
        # 把下一列整列併進這一列（每一欄的文字接在後面）
        r = need_row()
        i = rs.index(r)
        if i + 1 >= len(rs):
            raise SheetError("這已經是最後一列")
        b = rs[i + 1]
        cov = covered(rs)

        def top_of(c: int) -> Row:
            for j in range(i, -1, -1):
                if rs[j].spans.get(c, 1) > 1 and j + rs[j].spans[c] - 1 >= i:
                    return rs[j]
            return r

        touched = {r.id: r}
        for c in col_ids:
            if r.spans.get(c, 1) > 1:      # 這一格本來就蓋住下一列：合併範圍少一列
                r.spans[c] -= 1
                continue
            if (b.id, c) in cov:           # 下一列被更上面的合併格蓋住：交給下面的迴圈縮短
                continue
            t = b.get(c)
            dst = top_of(c) if (r.id, c) in cov else r
            if t and t != DASH:
                dst.cells[c] = (dst.get(c) + " " + t).strip() if dst.get(c) not in ("", DASH) else t
            if b.spans.get(c, 1) > 1:
                r.spans[c] = b.spans[c]
            touched[dst.id] = dst
        for j in range(0, i):
            up = rs[j]
            for cid, n in list(up.spans.items()):
                if j + n - 1 >= i + 1:
                    up.spans[cid] = n - 1
                    touched[up.id] = up
        for t in touched.values():
            _save_row(db, t)
        _save_row(db, r)
        db.conn.execute("DELETE FROM sheet_rows WHERE id=?", (b.id,))
        _renumber(db, mid)
        db.log_edit("sheet_rows", r.id, "merge_rows", None, str(b.id), "工作表")
    elif kind == "add_col":
        title = str(op.get("title") or "").strip() or "新欄"
        k = op.get("kind") if op.get("kind") in KIND_LABEL else "custom"
        after = int(op["after"]) if op.get("after") else None
        add_col(db, mid, k, title, after=after)
    elif kind == "rename_col":
        c = need_col()
        title = str(op.get("title") or "").strip()
        if not title:
            raise SheetError("欄名不可空白")
        db.conn.execute("UPDATE sheet_cols SET title=? WHERE id=?", (title, c))
    elif kind == "hide_col":
        c = need_col()
        db.conn.execute("UPDATE sheet_cols SET hidden=? WHERE id=?", (1 if op.get("hidden", True) else 0, c))
    elif kind == "width":
        c = need_col()
        db.conn.execute("UPDATE sheet_cols SET width=? WHERE id=?", (max(40, min(900, int(op.get("width") or 0))), c))
        db.conn.commit()
        return {"reload": False}
    elif kind == "move_col":
        c = need_col()
        order = [x.id for x in cs]
        i = order.index(c)
        j = i + (1 if op.get("dir") == "right" else -1)
        if 0 <= j < len(order):
            order[i], order[j] = order[j], order[i]
            db.conn.executemany("UPDATE sheet_cols SET pos=? WHERE id=?", [(p, cid) for p, cid in enumerate(order)])
    elif kind == "delete_col":
        c = need_col()
        if len(cs) <= 1:
            raise SheetError("至少要留一欄")
        snapshot(db, mid, f"刪除欄「{next(x.title for x in cs if x.id == c)}」前的自動備份")
        db.conn.execute("DELETE FROM sheet_cols WHERE id=?", (c,))
        for r in rs:
            if c in r.cells or c in r.spans:
                r.cells.pop(c, None)
                r.spans.pop(c, None)
                _save_row(db, r)
    elif kind == "set_extra":
        r = need_row()
        r.extra.update(op.get("extra") or {})
        _save_row(db, r)
    else:
        raise SheetError(f"不認得的動作：{kind}")
    db.conn.commit()
    return {"reload": True}


# ---------------------------------------------------------------------------
# 從現有的版本與還原結果建立
# ---------------------------------------------------------------------------

def version_title(v: dict) -> str:
    """欄標題，例：T0945《大佛頂…經》般剌蜜帝譯。"""
    t = v.get("name") or v.get("work") or ""
    if v.get("title"):
        t += f"《{v['title']}》"
    by = v.get("byline") or ""
    dyn = v.get("dynasty") or ""
    if by:
        t += by if (not dyn or by.startswith(dyn)) else f"{dyn} {by}"
    return t


def build_from_versions(db, mid: int) -> int:
    """用目前納入的版本與還原結果建立工作表（舊的會先備份再覆蓋）。回傳列數。"""
    from mantra.report.html import build_report

    ensure_schema(db)
    data = build_report(db, mid, compute_missing=False)
    if has_sheet(db, mid):
        snapshot(db, mid, "重新產生工作表前的自動備份")
        old_refs = refs(db, mid)
    else:
        old_refs = []
    clear(db, mid)
    vcols = [add_col(db, mid, "version", version_title(v), version_id=v["id"]) for v in data["versions"]]
    c_iast = add_col(db, mid, "iast", "IAST")
    c_tr = add_col(db, mid, "tr", "簡譯")
    add_col(db, mid, "note", "註解")
    n = 0
    for s in data["segments"]:
        cells = {vcols[j]: (v["text"] or DASH) for j, v in enumerate(s.versions) if j < len(vcols)}
        if s.chosen:
            cells[c_iast] = s.chosen["text"]
        add_row(db, mid, cells)
        n += 1
    for i, ref in enumerate(old_refs):
        add_ref(db, mid, ref["title"], ref["data"], i)
    db.conn.commit()
    return n


# ---------------------------------------------------------------------------
# 匯入／匯出 Excel
# ---------------------------------------------------------------------------

VERSION_HEAD_RE = re.compile(r"^\s*[A-Z]{1,2}\d{2,5}[A-Za-z]?")
NUM_HEADS = {"次序", "句序", "序", "編號", "#", "no", "No"}


def _kind_of(head: str) -> str | None:
    h = (head or "").strip()
    if not h:
        return None
    hl = h.lower()
    if hl.startswith("iast") or hl in ("梵文", "梵語", "sanskrit"):
        return "iast"
    if any(k in h for k in ("簡譯", "翻譯", "譯文", "意譯", "中譯")):
        return "tr"
    if any(k in h for k in ("註解", "注解", "備註", "說明", "註釋")):
        return "note"
    if VERSION_HEAD_RE.match(h) or "經" in h or "版" in h:
        return "version"
    return "custom"


def import_xlsx(db, data: bytes, name: str) -> tuple[int, dict]:
    """匯入使用者自己整理的 Excel（第一個工作表＝主表，其他工作表＝參考表）。回傳 (咒語 id, 統計)。"""
    import io

    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    ws = wb.worksheets[0]
    max_c = ws.max_column
    last = 0
    for r in range(1, ws.max_row + 1):
        if any(ws.cell(r, c).value not in (None, "") for c in range(1, max_c + 1)):
            last = r
    if last < 2:
        raise ValueError("第一個工作表沒有資料")
    heads = [str(ws.cell(1, c).value or "").strip() for c in range(1, max_c + 1)]

    def is_formula_or_num(v) -> bool:
        return isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("="))

    # 段落欄：沒有標題、在最左邊、內容是少數幾個文字（合併儲存格）的欄
    merged = {}
    for mr in ws.merged_cells.ranges:
        merged[(mr.min_row, mr.min_col)] = mr.max_row - mr.min_row + 1
    section_col = None
    num_col = None
    for c in range(1, min(max_c, 3) + 1):
        vals = [ws.cell(r, c).value for r in range(2, last + 1)]
        nonempty = [v for v in vals if v not in (None, "")]
        if heads[c - 1] in NUM_HEADS or (nonempty and all(is_formula_or_num(v) for v in nonempty)):
            num_col = c
        elif not heads[c - 1] and nonempty and section_col is None and (
                len(nonempty) <= max(1, (last - 1) // 3)
                or sum(1 for r in range(2, last + 1) if merged.get((r, c), 1) > 1) * 2 >= len(nonempty)):
            section_col = c  # 稀疏、或大多是往下合併的儲存格
    content_cols = [c for c in range(1, max_c + 1) if c not in (section_col, num_col)
                    and (heads[c - 1] or any(ws.cell(r, c).value not in (None, "") for r in range(2, last + 1)))]
    if not content_cols:
        raise ValueError("找不到任何內容欄")

    from mantra.names import short_name

    mid = db.add_mantra(short_name(name, 40) or "匯入的咒語", [], f"匯入 Excel：{name}")
    ensure_schema(db)
    colmap = {}
    has_note = any(_kind_of(heads[c - 1]) == "note" for c in content_cols)
    unnamed = 0
    for c in content_cols:
        h = heads[c - 1]
        k = _kind_of(h)
        if k is None:
            unnamed += 1
            if not has_note:
                k, h, has_note = "note", "註解", True
            else:
                k, h = "custom", "補充" if unnamed <= 2 else f"補充 {unnamed - 1}"
        cid = add_col(db, mid, k, h)
        w = ws.column_dimensions[openpyxl.utils.get_column_letter(c)].width
        if w:
            db.conn.execute("UPDATE sheet_cols SET width=? WHERE id=?", (int(min(900, max(60, w * 7.5))), cid))
        colmap[c] = cid
    n = 0
    for r in range(2, last + 1):
        cells, spans = {}, {}
        for c, cid in colmap.items():
            v = ws.cell(r, c).value
            if v is None:
                continue
            if isinstance(v, str) and v.startswith("="):
                continue
            t = str(v).strip() if not isinstance(v, float) or not v.is_integer() else str(int(v))
            if t:
                cells[cid] = t
            if (r, c) in merged and merged[(r, c)] > 1:
                spans[cid] = merged[(r, c)]
        for c, cid in colmap.items():
            if (r, c) in merged and merged[(r, c)] > 1:
                spans[cid] = merged[(r, c)]
        sec = ""
        if section_col:
            v = ws.cell(r, section_col).value
            sec = str(v).strip() if v not in (None, "") else ""
        add_row(db, mid, cells, sec, spans=spans)
        n += 1
    n_refs = 0
    for i, other in enumerate(wb.worksheets[1:]):
        grid = []
        for rr in other.iter_rows(values_only=True):
            grid.append(["" if v is None else str(v) for v in rr])
        while grid and not any(grid[-1]):
            grid.pop()
        if grid:
            add_ref(db, mid, other.title, grid, i)
            n_refs += 1
    db.log_edit("mantras", mid, "import_xlsx", None, name, "匯入 Excel")
    db.conn.commit()
    return mid, {"rows": n, "cols": len(colmap), "refs": n_refs,
                 "sections": sum(1 for r in rows(db, mid) if r.section)}


def export_xlsx(db, mid: int) -> bytes:
    """匯出成和使用者的 Excel 一樣的版面：段落｜次序｜各版本｜IAST｜簡譯｜註解…；含合併儲存格與凍結窗格。"""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    m = db.mantra(mid)
    cs = cols(db, mid)
    rs = rows(db, mid)
    wb = Workbook()
    ws = wb.active
    ws.title = "工作表"
    zh = Font(name="Microsoft JhengHei", size=10)
    zh_b = Font(name="Microsoft JhengHei", size=10, bold=True)
    iast_f = Font(name="Noto Sans", size=10)
    wrap = Alignment(wrap_text=True, vertical="top")
    head_fill = PatternFill("solid", fgColor="F3ECDD")
    ws.cell(1, 1, "段落").font = zh_b
    ws.cell(1, 2, "次序").font = zh_b
    for j, c in enumerate(cs):
        cell = ws.cell(1, 3 + j, c.title)
        cell.font = zh_b
        cell.alignment = wrap
        ws.column_dimensions[get_column_letter(3 + j)].width = max(10, (c.width or 220) / 7.5)
    for col in range(1, 3 + len(cs)):
        ws.cell(1, col).fill = head_fill
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 5
    cov = covered(rs)
    sec_span = sections(rs)
    for i, r in enumerate(rs):
        y = 2 + i
        ws.cell(y, 2, i + 1).font = zh
        if r.id in sec_span:
            cell = ws.cell(y, 1, r.section or None)
            cell.font = zh_b
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if sec_span[r.id] > 1:
                ws.merge_cells(start_row=y, start_column=1, end_row=y + sec_span[r.id] - 1, end_column=1)
        for j, c in enumerate(cs):
            if (r.id, c.id) in cov:
                continue
            cell = ws.cell(y, 3 + j, r.get(c.id) or None)
            cell.font = iast_f if c.kind == "iast" else zh
            cell.alignment = wrap
            n = r.spans.get(c.id, 1)
            if n > 1:
                ws.merge_cells(start_row=y, start_column=3 + j, end_row=min(y + n - 1, 1 + len(rs)), end_column=3 + j)
    ws.freeze_panes = "C2"
    for hidden in [c for c in cs if c.hidden]:
        ws.column_dimensions[get_column_letter(3 + cs.index(hidden))].hidden = True
    for ref in refs(db, mid):
        rws = wb.create_sheet(ref["title"][:31] or "參考")
        for row_ in ref["data"]:
            rws.append(row_)
    info = wb.create_sheet("說明")
    info.append(["咒語", m["name"] if m else ""])
    info.append(["經文來源", "CBETA 中華電子佛典協會（CC BY-NC-SA 3.0 TW），引用請註明經號、冊、頁、欄、行"])
    info.append(["注意", "梵語還原（IAST）是學術推測，不是確定答案"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 顯示輔助
# ---------------------------------------------------------------------------

_IAST_KEEP = re.compile(r"[^A-Za-zĀāĪīŪūṚṛṜṝḶḷḸḹṂṃṀṁḤḥṄṅÑñṬṭḌḍṆṇŚśṢṣÊêÂâÎîÔôÛû'’\-\s̀-ͯ]")


def clean_iast(text: str) -> str:
    """從自由書寫的 IAST 格取出可轉寫的部分：第一行、第一個「/」之前，去掉漢字與標點。"""
    t = (text or "").strip().split("\n")[0]
    t = re.split(r"\s*/\s*|／", t)[0]
    t = re.sub(r"[(（][^)）]*[)）]", " ", t)  # 括號內是補充或異讀，不轉寫
    t = t.replace("[", "").replace("]", "")
    t = _IAST_KEEP.sub(" ", t)
    t = t.replace("’", "'").replace("-", " ")
    # â ê î ô û 是使用者標示連音的寫法，轉寫時當成長音
    t = t.translate(str.maketrans("âêîôûÂÊÎÔÛ", "āeīoūĀEĪOŪ"))
    return " ".join(w for w in t.split() if w.strip("'"))


# ---------------------------------------------------------------------------
# Claude 還原（綜合各版本、夾注、上下文）
# ---------------------------------------------------------------------------

def cell_text(rs: list[Row], i: int, cid: int) -> str:
    """第 i 列某欄的文字；被合併格蓋住時，取合併範圍最上面那一格。"""
    for j in range(i - 1, -1, -1):
        n = rs[j].spans.get(cid, 1)
        if n > 1:
            return rs[j].get(cid) if j + n - 1 >= i else rs[i].get(cid)
    return rs[i].get(cid)


def row_inputs(rs: list[Row], cs: list[Col], i: int, ctx: int = 2) -> dict:
    """整理送給 Claude 的資料：各版本漢字、目前 IAST、簡譯、註解、前後列。"""
    r = rs[i]
    vers = []
    for c in cs:
        if c.kind == "version":
            t = cell_text(rs, i, c.id).strip()
            if t and t != DASH:
                vers.append(f"{c.title[:40]}：{t}")
    iast = first_col(cs, "iast")
    tr = first_col(cs, "tr")
    note = first_col(cs, "note")
    context = []
    for j in list(range(max(0, i - ctx), i)) + list(range(i + 1, min(len(rs), i + ctx + 1))):
        if iast:
            t = clean_iast(cell_text(rs, j, iast.id))
            if t:
                context.append(f"{'前' if j < i else '後'}{abs(j - i)} 列：{t}")
    return dict(versions=vers,
                current_iast=cell_text(rs, i, iast.id).strip() if iast else "",
                translation=cell_text(rs, i, tr.id).strip() if tr else "",
                note=cell_text(rs, i, note.id).strip() if note else "",
                context=context, row_id=r.id)


def save_ai(db, mid: int, rid: int, result: dict, model: str) -> None:
    """把 Claude 的還原結果存在這一列（不改動 IAST 格，使用者按「填入」才寫進去）。"""
    sheet_ai = {**result, "model": model, "at": time.time()}
    apply_op(db, mid, {"op": "set_extra", "row": rid, "extra": {"ai": sheet_ai}})


def ai_differs(r: Row, iast_text: str) -> bool:
    """Claude 的第一候選和目前 IAST 不同（忽略括號說明、大小寫、標點）。"""
    ai = (r.extra or {}).get("ai")
    if not ai or not ai.get("candidates"):
        return False
    norm = lambda s: re.sub(r"[\s\-'’.,;|/]", "", clean_iast(s).lower())  # noqa: E731
    return norm(ai["candidates"][0]["iast"]) != norm(iast_text)


def ai_mark(r: Row, iast_text: str) -> str:
    """IAST 格的小標記：filled＝內容是 Claude 填入且尚未人工修改；diff＝Claude 的建議和目前不同。"""
    ex = r.extra or {}
    if iast_text and ex.get("ai_filled") == iast_text:
        return "filled"
    return "diff" if iast_text and ai_differs(r, iast_text) else ""


# ---------------------------------------------------------------------------
# 不用 API：匯出提示 → 貼到 Claude 對話 → 把回答貼回來匯入
# ---------------------------------------------------------------------------

BATCH_SIZE = 25

CHAT_FORMAT = """\
【回答格式（很重要）】
只回傳一個 JSON（可以放在 ```json 程式碼區塊裡），不要其他文字。格式：
{"rows": [
  {"row": 列編號（題目裡的 #後面的數字，原樣照抄）,
   "candidates": [
     {"iast": "IAST，標準變音符號，詞間空格", "confidence": 0 到 1,
      "words": "逐詞：詞（詞幹、格數性或詞性）意義；用；分隔",
      "rationale": "依據：哪個版本的哪些字對應哪些梵音、夾注作用、版本差異、連音（150 字內）"}
   ],
   "caution": "需要特別留意的不確定處，沒有就空字串"}
]}
每一列都要回答，候選 1 到 3 個、最可能的放第一個。"""


def scope_rows(rs: list[Row], cs: list[Col], scope: str) -> list[int]:
    """依範圍取列的索引：section:<列id>、empty（IAST 空白）、all。"""
    iast = first_col(cs, "iast")
    idx = list(range(len(rs)))
    if scope.startswith("row:"):
        rid = int(scope.split(":", 1)[1] or 0)
        idx = [k for k, x in enumerate(rs) if x.id == rid]
        if not idx:
            raise SheetError("找不到這一列")
    elif scope.startswith("section:"):
        rid = int(scope.split(":", 1)[1] or 0)
        start = next((k for k, x in enumerate(rs) if x.id == rid), None)
        if start is None:
            raise SheetError("找不到這一列")
        while start > 0 and not rs[start].section:
            start -= 1
        end = start + 1
        while end < len(rs) and not rs[end].section:
            end += 1
        idx = list(range(start, end))
    elif scope == "empty":
        idx = [k for k in idx if not (iast and cell_text(rs, k, iast.id).strip())]
    return idx


def chat_prompt(rs: list[Row], cs: list[Col], idx: list[int], name: str, part: tuple[int, int] = (1, 1)) -> str:
    """一批列的完整提示（含規則與回答格式），讓使用者貼到 Claude 對話。"""
    from mantra.reconstruct.llm import RESTORE_SYSTEM

    out = [RESTORE_SYSTEM, "",
           f"以下是咒語「{name}」工作表的 {len(idx)} 列（第 {part[0]}/{part[1]} 批），依原本順序排列，"
           "前後列可以互相當作上下文。每列都有編號（#後面的數字），回答時原樣照抄。", ""]
    for k in idx:
        inp = row_inputs(rs, cs, k, ctx=0)
        out.append(f"#{inp['row_id']}（第 {k + 1} 列）")
        out += [f"  {v}" for v in inp["versions"]] or ["  （沒有版本文字）"]
        if inp["current_iast"]:
            out.append(f"  目前 IAST：{inp['current_iast']}")
        if inp["translation"]:
            out.append(f"  簡譯：{inp['translation']}")
        if inp["note"]:
            out.append(f"  註解：{inp['note'][:300]}")
    # 批次第一列之前、最後一列之後的 IAST 當作上下文
    iast = first_col(cs, "iast")
    if iast and idx:
        before = [clean_iast(cell_text(rs, j, iast.id)) for j in range(max(0, idx[0] - 2), idx[0])]
        after = [clean_iast(cell_text(rs, j, iast.id)) for j in range(idx[-1] + 1, min(len(rs), idx[-1] + 3))]
        if any(before) or any(after):
            out += ["", "【這一批前後的列（只供參考，不用回答）】"]
            out += [f"  前：{t}" for t in before if t] + [f"  後：{t}" for t in after if t]
    out += ["", CHAT_FORMAT]
    return "\n".join(out)


def parse_chat_reply(text: str) -> dict[int, dict]:
    """解析使用者貼回來的 Claude 回答。回傳 {列 id: {candidates, caution}}；格式不對拋出 SheetError。"""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    starts = [i for i in (t.find("{"), t.find("[")) if i >= 0]
    if not starts:
        raise SheetError("找不到 JSON。請把 Claude 的整段回答（含 { } ）貼上來")
    t = t[min(starts):]
    end = max(t.rfind("}"), t.rfind("]"))
    try:
        data = json.loads(t[:end + 1])
    except json.JSONDecodeError as e:
        raise SheetError(f"JSON 格式有誤（第 {e.lineno} 行附近）。回答可能被截斷，請請 Claude 重新完整輸出") from e
    items = data.get("rows", []) if isinstance(data, dict) else data
    out = {}
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        try:
            rid = int(str(it.get("row", "")).lstrip("#").strip())
        except ValueError:
            continue
        cands = []
        for c in (it.get("candidates") or [])[:3]:
            if not isinstance(c, dict):
                continue
            iast = " ".join(str(c.get("iast", "")).split())
            if not iast:
                continue
            try:
                conf = max(0.0, min(float(c.get("confidence", 0) or 0), 1.0))
            except (TypeError, ValueError):
                conf = 0.0
            cands.append({"iast": iast, "confidence": conf, "words": str(c.get("words", "") or ""),
                          "rationale": str(c.get("rationale", "") or "")})
        if cands:
            out[rid] = {"candidates": cands, "caution": str(it.get("caution", "") or "")}
    if not out:
        raise SheetError("回答裡沒有可用的列（需要 rows → row、candidates → iast）")
    return out


def apply_ai_results(db, mid: int, results: dict[int, dict], model: str, fill: bool) -> dict:
    """把 Claude 的結果存進各列；fill=True 時，IAST 空白的格子填入第一候選並標「AI」。"""
    rs, cs = rows(db, mid), cols(db, mid)
    ids = {r.id: k for k, r in enumerate(rs)}
    iast = first_col(cs, "iast")
    cov = covered(rs)
    saved = filled = 0
    unknown = []
    for rid, res in results.items():
        if rid not in ids:
            unknown.append(rid)
            continue
        save_ai(db, mid, rid, res, model)
        saved += 1
        if fill and iast and (rid, iast.id) not in cov and not cell_text(rs, ids[rid], iast.id).strip():
            top = res["candidates"][0]["iast"]
            apply_op(db, mid, {"op": "set", "row": rid, "col": iast.id, "text": top})
            apply_op(db, mid, {"op": "set_extra", "row": rid, "extra": {"ai_filled": top}})
            filled += 1
    return {"saved": saved, "filled": filled, "unknown": unknown}
