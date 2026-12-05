"""SQLite 資料庫（data/mantra.db）。人工修正一律另存一筆，不覆蓋原始推測。"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from mantra.paths import DB_PATH
from mantra.segment.splitter import Segment, Unit

SCHEMA = """
CREATE TABLE IF NOT EXISTS works (
    work TEXT PRIMARY KEY, title TEXT, byline TEXT, dynasty TEXT, vol TEXT
);
CREATE TABLE IF NOT EXISTS mantras (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, aliases TEXT DEFAULT '[]',
    query TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY, mantra_id INTEGER NOT NULL REFERENCES mantras(id),
    work TEXT, juan INTEGER, lb_start TEXT, lb_end TEXT, citation TEXT,
    text TEXT,              -- 含夾注的原文
    units TEXT,             -- JSON：[{char, notes, lb, gaiji}]
    score REAL, found_by TEXT, selected INTEGER DEFAULT 1,
    manual_splits TEXT      -- 使用者指定的切法，如「揭帝|揭帝|般羅揭帝」
);
CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES versions(id),
    idx INTEGER, hanzi TEXT, text TEXT, notes TEXT, label TEXT, basis TEXT,
    row_idx INTEGER         -- 對齊後屬於第幾列
);
CREATE TABLE IF NOT EXISTS reconstructions (
    id INTEGER PRIMARY KEY, segment_id INTEGER REFERENCES segments(id),
    iast TEXT, score REAL, source TEXT, rationale TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY, reconstruction_id INTEGER REFERENCES reconstructions(id),
    word TEXT, stem TEXT, pos TEXT, inflection TEXT, meaning TEXT, sandhi_rule TEXT
);
CREATE TABLE IF NOT EXISTS explanations (
    id INTEGER PRIMARY KEY, version_id INTEGER, seg_idx INTEGER, hanzi TEXT,
    iast TEXT,              -- 解說時採用的 IAST
    detail TEXT,            -- JSON：詞分本、連音、詞法、語義、對音考證（LLM 推測）
    model TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS human_edits (
    id INTEGER PRIMARY KEY, target TEXT, target_id INTEGER, field TEXT,
    old_value TEXT, new_value TEXT, note TEXT, created_at REAL
);
"""


class DB:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """舊資料庫補上新欄位（Phase 5：還原結果記錄版本、句序、漢字與詳細依據）。"""
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(reconstructions)")}
        for name, typ in (("version_id", "INTEGER"), ("seg_idx", "INTEGER"), ("hanzi", "TEXT"),
                          ("rank", "INTEGER"), ("detail", "TEXT")):
            if name not in cols:
                self.conn.execute(f"ALTER TABLE reconstructions ADD COLUMN {name} {typ}")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- 經目 ---------------------------------------------------------------
    def upsert_work(self, work: str, title: str = "", byline: str = "", dynasty: str = "", vol: str = "") -> None:
        self.conn.execute(
            "INSERT INTO works VALUES (?,?,?,?,?) ON CONFLICT(work) DO UPDATE SET "
            "title=COALESCE(NULLIF(excluded.title,''),title), byline=COALESCE(NULLIF(excluded.byline,''),byline),"
            "dynasty=COALESCE(NULLIF(excluded.dynasty,''),dynasty), vol=COALESCE(NULLIF(excluded.vol,''),vol)",
            (work, title, byline, dynasty, vol),
        )
        self.conn.commit()

    def work(self, work: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM works WHERE work=?", (work,)).fetchone()

    # -- 咒語與版本 ---------------------------------------------------------
    def add_mantra(self, name: str, aliases: list[str] | None = None, query: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO mantras (name, aliases, query, created_at) VALUES (?,?,?,?)",
            (name, json.dumps(aliases or [], ensure_ascii=False), query, time.time()),
        )
        self.conn.commit()
        return cur.lastrowid

    def mantras(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM mantras ORDER BY id").fetchall()

    def mantra(self, mantra_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM mantras WHERE id=?", (mantra_id,)).fetchone()

    def add_version(self, mantra_id: int, *, work: str, juan: int, lb_start: str, lb_end: str,
                    citation: str, units: list[Unit], score: float, found_by: str,
                    selected: bool = True) -> int:
        text = "".join(u.text for u in units)
        cur = self.conn.execute(
            "INSERT INTO versions (mantra_id, work, juan, lb_start, lb_end, citation, text, units, score,"
            " found_by, selected) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (mantra_id, work, juan, lb_start, lb_end, citation, text,
             json.dumps([u.to_dict() for u in units], ensure_ascii=False), score, found_by, int(selected)),
        )
        self.conn.commit()
        return cur.lastrowid

    def versions(self, mantra_id: int, selected_only: bool = True) -> list[sqlite3.Row]:
        q = "SELECT * FROM versions WHERE mantra_id=?" + (" AND selected=1" if selected_only else "")
        return self.conn.execute(q + " ORDER BY id", (mantra_id,)).fetchall()

    def version(self, version_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM versions WHERE id=?", (version_id,)).fetchone()

    @staticmethod
    def units(row: sqlite3.Row) -> list[Unit]:
        return [Unit.from_dict(d) for d in json.loads(row["units"])]

    def set_selected(self, version_id: int, selected: bool) -> None:
        self.conn.execute("UPDATE versions SET selected=? WHERE id=?", (int(selected), version_id))
        self.conn.commit()

    def set_manual_splits(self, version_id: int, spec: str | None, note: str = "") -> None:
        old = self.version(version_id)["manual_splits"]
        self.conn.execute("UPDATE versions SET manual_splits=? WHERE id=?", (spec, version_id))
        self.log_edit("versions", version_id, "manual_splits", old, spec, note)

    # -- 分句 ---------------------------------------------------------------
    def replace_segments(self, version_id: int, segments: list[Segment], rows: list[int] | None = None) -> list[int]:
        self.conn.execute("DELETE FROM segments WHERE version_id=?", (version_id,))
        ids = []
        for k, s in enumerate(segments):
            cur = self.conn.execute(
                "INSERT INTO segments (version_id, idx, hanzi, text, notes, label, basis, row_idx)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (version_id, s.index, s.hanzi, s.text, json.dumps(s.notes, ensure_ascii=False), s.label,
                 s.basis, rows[k] if rows else None),
            )
            ids.append(cur.lastrowid)
        self.conn.commit()
        return ids

    def segments(self, version_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM segments WHERE version_id=? ORDER BY idx", (version_id,)).fetchall()

    # -- 還原結果 -------------------------------------------------------------
    def save_reconstructions(self, segment_id: int, version_id: int, seg_idx: int, hanzi: str,
                             candidates: list, analyses: list[dict] | None = None) -> list[int]:
        """存一句的候選。先刪掉同一句（同版本、同句序、同漢字）舊的推測，人工修正（human）保留。"""
        old = self.conn.execute(
            "SELECT id FROM reconstructions WHERE version_id=? AND seg_idx=? AND hanzi=? AND source!='human'",
            (version_id, seg_idx, hanzi)).fetchall()
        for (rid,) in old:
            self.conn.execute("DELETE FROM analyses WHERE reconstruction_id=?", (rid,))
            self.conn.execute("DELETE FROM reconstructions WHERE id=?", (rid,))
        ids = []
        for rank, c in enumerate(candidates, 1):
            cur = self.conn.execute(
                "INSERT INTO reconstructions (segment_id, iast, score, source, rationale, created_at,"
                " version_id, seg_idx, hanzi, rank, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (segment_id, c.text, c.score, c.source, c.rationale, time.time(), version_id, seg_idx,
                 hanzi, rank, json.dumps(c.to_dict(), ensure_ascii=False)))
            ids.append(cur.lastrowid)
        if ids and analyses:
            for a in analyses:
                self.conn.execute(
                    "INSERT INTO analyses (reconstruction_id, word, stem, pos, inflection, meaning, sandhi_rule)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (ids[0], a["word"], a["stem"], a["pos"], a["grammar"], a["meaning"], a.get("sandhi", "")))
        self.conn.commit()
        return ids

    def reconstructions(self, version_id: int, seg_idx: int | None = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM reconstructions WHERE version_id=?"
        args: list = [version_id]
        if seg_idx is not None:
            q += " AND seg_idx=?"
            args.append(seg_idx)
        # 人工修正排最前（最新的一筆優先），其餘依名次
        return self.conn.execute(
            q + " ORDER BY seg_idx, source='human' DESC, CASE WHEN source='human' THEN -id ELSE rank END",
            args).fetchall()

    def segment(self, segment_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM segments WHERE id=?", (segment_id,)).fetchone()

    def add_human_reconstruction(self, segment_id: int, version_id: int, seg_idx: int, hanzi: str,
                                 iast: str, note: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO reconstructions (segment_id, iast, score, source, rationale, created_at,"
            " version_id, seg_idx, hanzi, rank) VALUES (?,?,?,?,?,?,?,?,?,0)",
            (segment_id, iast, 1.0, "human", note or "人工修正", time.time(), version_id, seg_idx, hanzi))
        self.conn.commit()
        return cur.lastrowid

    def delete_reconstruction(self, rid: int) -> None:
        self.conn.execute("DELETE FROM analyses WHERE reconstruction_id=?", (rid,))
        self.conn.execute("DELETE FROM reconstructions WHERE id=?", (rid,))
        self.conn.commit()

    def analyses(self, reconstruction_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM analyses WHERE reconstruction_id=? ORDER BY id", (reconstruction_id,)).fetchall()

    # -- Claude 逐句解說（LLM 推測，另存，不影響還原結果） --------------------
    def add_explanation(self, version_id: int, seg_idx: int, hanzi: str, iast: str, detail: dict,
                        model: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO explanations (version_id, seg_idx, hanzi, iast, detail, model, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (version_id, seg_idx, hanzi, iast, json.dumps(detail, ensure_ascii=False), model, time.time()))
        self.conn.commit()
        return cur.lastrowid

    def explanation(self, version_id: int, seg_idx: int, hanzi: str) -> dict | None:
        """這一句最新的解說；漢字不同（重新分句過）就不算。"""
        row = self.conn.execute(
            "SELECT * FROM explanations WHERE version_id=? AND seg_idx=? AND hanzi=? ORDER BY id DESC LIMIT 1",
            (version_id, seg_idx, hanzi)).fetchone()
        if row is None:
            return None
        return {**json.loads(row["detail"]), "iast": row["iast"], "model": row["model"], "id": row["id"]}

    # -- 人工修正紀錄 -------------------------------------------------------
    def log_edit(self, target: str, target_id: int, field: str, old, new, note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO human_edits (target, target_id, field, old_value, new_value, note, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (target, target_id, field, old, new, note, time.time()),
        )
        self.conn.commit()

    def edits(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM human_edits ORDER BY id").fetchall()
