"""梵語字典：Monier-Williams Sanskrit-English Dictionary（1899），Cologne Digital Sanskrit Dictionaries。

來源：https://github.com/sanskrit-lexicon/csl-orig 的 v02/mw/mw.txt
授權：CC BY-NC-SA 3.0（© The Sanskrit Library and Thomas Malten），非商業使用、須註明出處。

`mantra setup-lexicon` 會下載原檔（約 50 MB）並轉成 data/lexicon/mw.sqlite。
"""

from __future__ import annotations

import re
import sqlite3
import threading
import unicodedata
import urllib.request
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from indic_transliteration import sanscript

from mantra.paths import LEXICON_DIR

MW_URL = "https://raw.githubusercontent.com/sanskrit-lexicon/csl-orig/master/v02/mw/mw.txt"
MW_TXT = LEXICON_DIR / "mw.txt"
MW_DB = LEXICON_DIR / "mw.sqlite"
MW_CITATION = (
    "Monier-Williams, Sanskrit-English Dictionary (1899), Cologne Digital Sanskrit Dictionaries, "
    "https://www.sanskrit-lexicon.uni-koeln.de （CC BY-NC-SA 3.0）"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    lnum TEXT PRIMARY KEY, key TEXT, iast TEXT, k2 TEXT, hom TEXT,
    lex TEXT, verb TEXT, classes TEXT, meaning TEXT, page TEXT
);
CREATE INDEX IF NOT EXISTS idx_iast ON entries(iast);
CREATE TABLE IF NOT EXISTS verb_forms (form TEXT, root TEXT, class TEXT, voice TEXT);
CREATE INDEX IF NOT EXISTS idx_vf ON verb_forms(form);
"""
_S_RE = re.compile(r"<s>([^<]+)</s>")
_CL_RE = re.compile(r"<ab>cl\.</ab> (\d+)\.")


def _present_forms(k1: str, k2: str, body: str, is_root: bool) -> list[tuple[str, str, str, str]]:
    """從動詞詞條開頭取出現在式第三人稱單數（harati、˚lati、-gacchati），回傳 (形, 詞根, 類, 語態)。"""
    head = body.split("¦", 1)[-1][:320]
    parts = [p for p in re.split(r"[-—√ ]", _strip_accents(k2)) if p]
    if len(parts) >= 2 and ("<ab>cl.</ab>" in head or re.search(r"<s>-\S+t[ie]</s>", head) or is_root):
        root = parts[-1]  # 帶字首的動詞（anu-gam）：詞根是最後一段
    elif is_root:
        root = k1
    else:
        return []
    cls_m = _CL_RE.search(head)
    cls = cls_m.group(1) if cls_m else ""
    voice = "Ā" if re.search(r"<ab>Ā\.</ab>\s*(?:\([^)]*\)\s*)?<s>", head) and "<ab>P.</ab>" not in head else "P"
    out = []
    for raw in _S_RE.findall(head):
        f = _strip_accents(raw).strip().lstrip("-")
        if f.startswith("˚"):
            suf = f[1:]
            idx = root.rfind(suf[:1]) if suf else -1
            if idx < 0:
                continue
            f = root[:idx] + suf
        if not re.fullmatch(r"[A-Za-z~]+(ti|te)", f) or len(f) < 4:
            continue
        out.append((slp1_to_iast(f), slp1_to_iast(root), cls, "Ā" if f.endswith("te") else voice))
    return out


def slp1_to_iast(s: str) -> str:
    return sanscript.transliterate(s, sanscript.SLP1, sanscript.IAST)


def _strip_accents(k2: str) -> str:
    return re.sub(r"[/\\^]", "", k2)


def k2_parts(k2: str) -> list[str]:
    """MW 的 k2 欄以 - 或 — 標出複合詞結構：「sa/M-gata」→ ["saṃ", "gata"]。"""
    parts = [p for p in re.split(r"[-—]", _strip_accents(k2)) if p]
    return [slp1_to_iast(p) for p in parts]


_TAG_KEEP = re.compile(r"</?(ab|lex|lang|etym|i|bot|zoo|s1|gk|hom|bio)[^>]*>")


def _clean_meaning(body: str) -> str:
    t = body.split("¦", 1)[-1]
    t = re.sub(r"<info[^>]*/>", "", t)
    t = re.sub(r"<ls[^>]*>.*?</ls>", "", t)
    t = re.sub(r"<s>(.*?)</s>", lambda m: slp1_to_iast(_strip_accents(m.group(1))), t)
    t = _TAG_KEEP.sub("", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"\{\{[^}]*\}\}", "", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s*[;,]\s*(?=[;,.]|$)", "", t)
    t = re.sub(r"\(\s*\)", "", t).strip(" ;,")
    return t


_HEAD_RE = re.compile(r"<L>([^<]+)<pc>([^<]+)<k1>([^<]+)<k2>([^<]+)(?:<h>([^<]+))?<e>([^\s<]+)")


def build_lexicon(mw_txt: Path = MW_TXT, db_path: Path = MW_DB, max_senses: int = 4) -> int:
    """把 mw.txt 轉成 SQLite。同一詞條的前幾個義項合併成一欄。回傳詞條數。"""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    rows = []
    verb_rows: list[tuple[str, str, str, str]] = []
    cur = None
    with open(mw_txt, encoding="utf-8") as f:
        record: list[str] = []
        for line in f:
            if line.startswith("<L>"):
                record = [line]
            elif line.startswith("<LEND>"):
                head = _HEAD_RE.match(record[0])
                if head:
                    lnum, pc, k1, k2, hom, e = head.groups()
                    body = " ".join(record[1:])
                    info_lex = re.search(r'<info lex="([^"]*)"', body)
                    info_verb = re.search(r'<info verb="([^"]*)"(?: cp="([^"]*)")?', body)
                    meaning = _clean_meaning(body)
                    verb_rows += _present_forms(k1, k2, body, bool(info_verb))
                    is_main = re.fullmatch(r"\d+", e) is not None
                    if is_main or cur is None or cur["key"] != k1:
                        cur = {
                            "lnum": lnum, "key": k1, "iast": slp1_to_iast(k1), "k2": k2, "hom": hom or "",
                            "lex": info_lex.group(1) if info_lex and info_lex.group(1) != "inh" else "",
                            "verb": info_verb.group(1) if info_verb else "",
                            "classes": (info_verb.group(2) or "") if info_verb else "",
                            "senses": [meaning] if meaning else [], "page": pc,
                        }
                        rows.append(cur)
                    else:
                        if info_lex and info_lex.group(1) not in ("inh", "") and not cur["lex"]:
                            cur["lex"] = info_lex.group(1)
                        elif info_lex and info_lex.group(1) not in ("inh", "", cur["lex"]):
                            # 同一詞條後面的義項有另一種詞性（如 pāra n.），另開一筆
                            cur = dict(cur, lnum=lnum, lex=info_lex.group(1), senses=[meaning] if meaning else [])
                            rows.append(cur)
                            continue
                        if meaning and len(cur["senses"]) < max_senses:
                            cur["senses"].append(meaning)
                record = []
            elif record:
                record.append(line.rstrip("\n"))
    conn.executemany(
        "INSERT OR REPLACE INTO entries VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(r["lnum"], r["key"], r["iast"], r["k2"], r["hom"], r["lex"], r["verb"], r["classes"],
          "; ".join(r["senses"])[:600], r["page"]) for r in rows],
    )
    conn.executemany("INSERT INTO verb_forms VALUES (?,?,?,?)", sorted(set(verb_rows)))
    conn.commit()
    conn.close()
    return len(rows)


def download_mw(dest: Path = MW_TXT) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(MW_URL, headers={"User-Agent": "mantra-tool/0.1 (lexicon setup)"})
    # 先寫到 .part，下載完整才改名；中斷時不會留下半個檔案被當成已下載
    part = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    part.replace(dest)
    return dest


_GENDER_HEAD = re.compile(r"^(mfn\.|mf\([^)]*\)n\.|m\. ?n\.|m\. ?f\.|m\.|f\.|n\.)")


@dataclass(frozen=True)
class Entry:
    lnum: str
    iast: str
    k2: str
    hom: str
    lex: str  # 例：m、n、f、m:f:n、m:f#A:n、ind
    verb: str  # genuineroot 等；非動詞為空字串
    classes: str  # 動詞類別，如 1P,10Ā
    meaning: str
    page: str

    @property
    def genders(self) -> set[str]:
        out = {g.split("#")[0] for g in self.lex.split(":") if g and g != "ind"}
        if not out and not self.lex:
            # 部分詞條沒有 <info lex>，改從字義開頭的 mfn. / m. / f. / n. 判斷
            m = _GENDER_HEAD.match(self.meaning)
            if m:
                head = m.group(1)
                out = {"m", "f", "n"} if head.startswith("mf") else set(head.replace(".", "").replace(" ", ""))
        return out

    @property
    def fem_stems(self) -> list[str]:
        """形容詞的陰性詞幹結尾，如 m:f#A:n → ["ā"]；m:f#I:n → ["ī"]。"""
        out = []
        for g in self.lex.split(":"):
            if g.startswith("f#"):
                out.append(slp1_to_iast(g[2:]).lower())
        return out

    @property
    def is_root(self) -> bool:
        return bool(self.verb)

    @property
    def is_indeclinable(self) -> bool:
        return self.lex == "ind"

    @property
    def parts(self) -> list[str]:
        return k2_parts(self.k2)


class Lexicon:
    def __init__(self, db_path: Path | str = MW_DB) -> None:
        self.path = Path(db_path)
        if not self.path.exists():
            raise FileNotFoundError(f"找不到字典 {self.path}，請先執行：mantra setup-lexicon")
        # 圖形介面會在不同執行緒查字典：連線可跨執行緒共用，查詢時加鎖
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self._lock = threading.Lock()

    @lru_cache(maxsize=100_000)
    def lookup(self, iast: str) -> tuple[Entry, ...]:
        key = unicodedata.normalize("NFC", iast)
        with self._lock:
            rows = self.conn.execute(
                "SELECT lnum, iast, k2, hom, lex, verb, classes, meaning, page FROM entries WHERE iast=? "
                "ORDER BY CAST(lnum AS REAL)", (key,)).fetchall()
        return tuple(Entry(*r) for r in rows)

    @lru_cache(maxsize=100_000)
    def verb_forms(self, form: str) -> tuple[tuple[str, str, str], ...]:
        """現在式第三人稱單數 → ((詞根, 類別, 語態), …)，例：harati → (("hṛ", "1", "P"),)。"""
        with self._lock:
            rows = self.conn.execute(
                "SELECT root, MAX(class), voice FROM verb_forms WHERE form=? GROUP BY root, voice "
                "ORDER BY COUNT(*) DESC", (form,)).fetchall()
        return tuple(rows)

    def exists(self, iast: str) -> bool:
        return bool(self.lookup(iast))


@lru_cache(maxsize=1)
def default_lexicon() -> Lexicon:
    return Lexicon()
