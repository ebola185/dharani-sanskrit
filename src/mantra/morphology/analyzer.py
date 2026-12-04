"""詞法分析：一個 IAST 詞 → 所有可能的解析（詞幹、詞性、屈折、字義）。

方法（全部是規則法，不呼叫外部服務）：

1. 咒語用語表（config/mantra_words.yaml）：種子字與套語優先，不硬套一般詞法。
2. 不變詞：Monier-Williams 標為 ind. 的詞。
3. 名詞／形容詞：依詞尾表反推詞幹，再到 MW 確認詞幹存在且性別相符。
   同一形式可能有多種解析（例：gate = gata 的陽／中性單數處格，或 gatā 的陰性單數呼格），
   全部列出，不擅自只留一個。
4. 動詞：MW 收錄的現在式第三人稱單數（如 harati）建成索引，
   再由此推出命令式（hara、haratu）等常見咒語用法。
5. 過去分詞：常見詞根對照表 ＋ 規則推測（標示為推測）。
6. 複合詞前段：詞幹本身（無詞尾）若存在於 MW，列為「複合詞前段」。

每筆結果附 source（mantra-table / mw / rule）與 confidence（0–1），
報告中須同時呈現，不可把推測當成定論。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from ..paths import CONFIG_DIR
from .lexicon import Entry, Lexicon

CASES = {
    "nom": "主格", "acc": "業格", "ins": "具格", "dat": "與格",
    "abl": "從格", "gen": "屬格", "loc": "處格", "voc": "呼格",
}
NUMBERS = {"sg": "單數", "du": "雙數", "pl": "複數"}
GENDERS = {"m": "陽性", "f": "陰性", "n": "中性"}

# ---------------------------------------------------------------------------
# 名詞詞尾表：(詞幹類型, 性別, 詞尾, [(格, 數), …])
# 詞幹類型以「詞幹結尾」表示，詞尾以「從詞幹結尾開始被取代的部分」表示。
# 例：("a", "m", "ena", [("ins","sg")]) 表示 deva → devena。
# ---------------------------------------------------------------------------


def _t(spec: str) -> list[tuple[str, str]]:
    return [tuple(x.split(".")) for x in spec.split()]  # type: ignore[misc]


_NOMINAL: list[tuple[str, str, str, list[tuple[str, str]]]] = []


def _add(stem_end: str, gender: str, table: dict[str, str]) -> None:
    for ending, spec in table.items():
        _NOMINAL.append((stem_end, gender, ending, _t(spec)))


_A_COMMON = {
    "ena": "ins.sg", "āya": "dat.sg", "āt": "abl.sg", "asya": "gen.sg", "e": "loc.sg",
    "ābhyām": "ins.du dat.du abl.du", "ayoḥ": "gen.du loc.du",
    "aiḥ": "ins.pl", "ebhyaḥ": "dat.pl abl.pl", "ānām": "gen.pl", "eṣu": "loc.pl",
}
_add("a", "m", {"aḥ": "nom.sg", "am": "acc.sg", "a": "voc.sg", "au": "nom.du acc.du voc.du",
                "āḥ": "nom.pl voc.pl", "ān": "acc.pl", **_A_COMMON})
_add("a", "n", {"am": "nom.sg acc.sg", "a": "voc.sg", "e": "nom.du acc.du voc.du loc.sg",
                "āni": "nom.pl acc.pl voc.pl",
                **{k: v for k, v in _A_COMMON.items() if k != "e"}})
_add("ā", "f", {"ā": "nom.sg", "ām": "acc.sg", "ayā": "ins.sg", "āyai": "dat.sg",
                "āyāḥ": "abl.sg gen.sg", "āyām": "loc.sg", "e": "voc.sg nom.du acc.du voc.du",
                "ābhyām": "ins.du dat.du abl.du", "ayoḥ": "gen.du loc.du",
                "āḥ": "nom.pl acc.pl voc.pl", "ābhiḥ": "ins.pl", "ābhyaḥ": "dat.pl abl.pl",
                "ānām": "gen.pl", "āsu": "loc.pl"})
_add("i", "m", {"iḥ": "nom.sg", "im": "acc.sg", "inā": "ins.sg", "aye": "dat.sg",
                "eḥ": "abl.sg gen.sg", "au": "loc.sg", "e": "voc.sg", "ī": "nom.du acc.du voc.du",
                "ibhyām": "ins.du dat.du abl.du", "yoḥ": "gen.du loc.du", "ayaḥ": "nom.pl voc.pl",
                "īn": "acc.pl", "ibhiḥ": "ins.pl", "ibhyaḥ": "dat.pl abl.pl", "īnām": "gen.pl",
                "iṣu": "loc.pl"})
_add("i", "f", {"iḥ": "nom.sg", "im": "acc.sg", "yā": "ins.sg", "aye": "dat.sg", "yai": "dat.sg",
                "eḥ": "abl.sg gen.sg", "yāḥ": "abl.sg gen.sg", "au": "loc.sg", "yām": "loc.sg",
                "e": "voc.sg", "ī": "nom.du acc.du voc.du", "ibhyām": "ins.du dat.du abl.du",
                "yoḥ": "gen.du loc.du", "ayaḥ": "nom.pl voc.pl", "īḥ": "acc.pl", "ibhiḥ": "ins.pl",
                "ibhyaḥ": "dat.pl abl.pl", "īnām": "gen.pl", "iṣu": "loc.pl"})
_add("i", "n", {"i": "nom.sg acc.sg voc.sg", "e": "voc.sg", "inā": "ins.sg", "ine": "dat.sg",
                "inaḥ": "abl.sg gen.sg", "ini": "loc.sg", "īni": "nom.pl acc.pl voc.pl"})
_add("ī", "f", {"ī": "nom.sg", "īm": "acc.sg", "yā": "ins.sg", "yai": "dat.sg",
                "yāḥ": "abl.sg gen.sg", "yām": "loc.sg", "i": "voc.sg", "yau": "nom.du acc.du voc.du",
                "ībhyām": "ins.du dat.du abl.du", "yoḥ": "gen.du loc.du", "yaḥ": "nom.pl voc.pl",
                "īḥ": "acc.pl", "ībhiḥ": "ins.pl", "ībhyaḥ": "dat.pl abl.pl", "īnām": "gen.pl",
                "īṣu": "loc.pl"})
_add("u", "m", {"uḥ": "nom.sg", "um": "acc.sg", "unā": "ins.sg", "ave": "dat.sg",
                "oḥ": "abl.sg gen.sg", "au": "loc.sg", "o": "voc.sg", "ū": "nom.du acc.du voc.du",
                "ubhyām": "ins.du dat.du abl.du", "voḥ": "gen.du loc.du", "avaḥ": "nom.pl voc.pl",
                "ūn": "acc.pl", "ubhiḥ": "ins.pl", "ubhyaḥ": "dat.pl abl.pl", "ūnām": "gen.pl",
                "uṣu": "loc.pl"})
_add("u", "f", {"uḥ": "nom.sg", "um": "acc.sg", "vā": "ins.sg", "ave": "dat.sg", "vai": "dat.sg",
                "oḥ": "abl.sg gen.sg", "vāḥ": "abl.sg gen.sg", "au": "loc.sg", "vām": "loc.sg",
                "o": "voc.sg", "avaḥ": "nom.pl voc.pl", "ūḥ": "acc.pl"})
_add("u", "n", {"u": "nom.sg acc.sg voc.sg", "o": "voc.sg", "unā": "ins.sg", "une": "dat.sg",
                "unaḥ": "abl.sg gen.sg", "uni": "loc.sg", "ūni": "nom.pl acc.pl voc.pl"})
_add("ū", "f", {"ūḥ": "nom.sg", "vam": "acc.sg", "vā": "ins.sg", "ve": "dat.sg", "vai": "dat.sg",
                "vaḥ": "abl.sg gen.sg nom.pl", "vi": "loc.sg", "vām": "loc.sg", "u": "voc.sg"})
_add("ṛ", "m", {"ā": "nom.sg", "āram": "acc.sg", "aram": "acc.sg", "rā": "ins.sg", "re": "dat.sg",
                "uḥ": "abl.sg gen.sg", "ari": "loc.sg", "aḥ": "voc.sg", "ārau": "nom.du acc.du voc.du",
                "āraḥ": "nom.pl voc.pl", "araḥ": "nom.pl voc.pl", "ṝn": "acc.pl", "ṛbhiḥ": "ins.pl",
                "ṛbhyaḥ": "dat.pl abl.pl", "ṝṇām": "gen.pl", "ṛṣu": "loc.pl"})
_add("ṛ", "f", {"ā": "nom.sg", "aram": "acc.sg", "rā": "ins.sg", "re": "dat.sg",
                "uḥ": "abl.sg gen.sg", "ari": "loc.sg", "aḥ": "voc.sg", "araḥ": "nom.pl voc.pl",
                "ṝḥ": "acc.pl"})
_add("an", "m", {"ā": "nom.sg", "ānam": "acc.sg", "nā": "ins.sg", "ne": "dat.sg",
                 "naḥ": "abl.sg gen.sg acc.pl", "ni": "loc.sg", "ani": "loc.sg", "an": "voc.sg",
                 "ānau": "nom.du acc.du voc.du", "ānaḥ": "nom.pl voc.pl", "abhiḥ": "ins.pl",
                 "abhyaḥ": "dat.pl abl.pl", "nām": "gen.pl", "asu": "loc.pl"})
_add("an", "n", {"a": "nom.sg acc.sg", "an": "voc.sg", "nā": "ins.sg", "ne": "dat.sg",
                 "naḥ": "abl.sg gen.sg", "ni": "loc.sg", "ani": "loc.sg", "āni": "nom.pl acc.pl voc.pl"})
_add("in", "m", {"ī": "nom.sg", "inam": "acc.sg", "inā": "ins.sg", "ine": "dat.sg",
                 "inaḥ": "abl.sg gen.sg nom.pl acc.pl voc.pl", "ini": "loc.sg", "in": "voc.sg",
                 "ibhiḥ": "ins.pl", "ibhyaḥ": "dat.pl abl.pl", "inām": "gen.pl", "iṣu": "loc.pl"})
_add("as", "n", {"aḥ": "nom.sg acc.sg voc.sg", "asā": "ins.sg", "ase": "dat.sg",
                 "asaḥ": "abl.sg gen.sg", "asi": "loc.sg", "āṃsi": "nom.pl acc.pl voc.pl",
                 "obhiḥ": "ins.pl", "obhyaḥ": "dat.pl abl.pl", "asām": "gen.pl", "aḥsu": "loc.pl"})
# -vat / -mat（bhagavat）及現在分詞 -at
for _suf in ("vat", "mat"):
    _b = _suf[:-2]  # v / m
    _add(_suf, "m", {f"{_b}ān": "nom.sg", f"{_b}antam": "acc.sg", f"{_b}atā": "ins.sg",
                     f"{_b}ate": "dat.sg", f"{_b}ataḥ": "abl.sg gen.sg acc.pl", f"{_b}ati": "loc.sg",
                     f"{_b}an": "voc.sg", f"{_b}antau": "nom.du acc.du voc.du",
                     f"{_b}antaḥ": "nom.pl voc.pl", f"{_b}adbhiḥ": "ins.pl",
                     f"{_b}adbhyaḥ": "dat.pl abl.pl", f"{_b}atām": "gen.pl", f"{_b}atsu": "loc.pl"})
    _add(_suf, "n", {f"{_b}at": "nom.sg acc.sg voc.sg", f"{_b}atā": "ins.sg", f"{_b}ate": "dat.sg",
                     f"{_b}ataḥ": "abl.sg gen.sg", f"{_b}ati": "loc.sg"})
_add("at", "m", {"an": "nom.sg voc.sg", "antam": "acc.sg", "atā": "ins.sg", "ate": "dat.sg",
                 "ataḥ": "abl.sg gen.sg acc.pl", "ati": "loc.sg", "antaḥ": "nom.pl voc.pl",
                 "atām": "gen.pl"})
# arhat、mahat 等 -at 形容詞的強語幹
_add("at", "m", {"ān": "nom.sg", "āntam": "acc.sg", "āntaḥ": "nom.pl voc.pl"})

# 陰性詞幹由陽性 -a 形容詞衍生（gata → gatā），或 -ī 陰性（traya → trayī）
_FEM_DERIVED = {"ā": "a", "ī": "a"}

# 動詞：現在式第三人稱單數 → 其他常用形式（以詞尾替換）
_VERB_FROM_3SG = [
    # (3sg 詞尾, 新詞尾, 說明, 特徵)
    ("ati", "a", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"}),
    ("ati", "atu", "命令式 第三人稱 單數 主動", {"mood": "命令式", "person": "3", "number": "sg", "voice": "P"}),
    ("ati", "ati", "現在式 第三人稱 單數 主動", {"tense": "現在式", "person": "3", "number": "sg", "voice": "P"}),
    ("ati", "antu", "命令式 第三人稱 複數 主動", {"mood": "命令式", "person": "3", "number": "pl", "voice": "P"}),
    ("ati", "ata", "命令式 第二人稱 複數 主動", {"mood": "命令式", "person": "2", "number": "pl", "voice": "P"}),
    ("ati", "āmi", "現在式 第一人稱 單數 主動", {"tense": "現在式", "person": "1", "number": "sg", "voice": "P"}),
    ("ate", "asva", "命令式 第二人稱 單數 中間", {"mood": "命令式", "person": "2", "number": "sg", "voice": "Ā"}),
    ("ate", "atām", "命令式 第三人稱 單數 中間", {"mood": "命令式", "person": "3", "number": "sg", "voice": "Ā"}),
    ("ate", "ate", "現在式 第三人稱 單數 中間", {"tense": "現在式", "person": "3", "number": "sg", "voice": "Ā"}),
    ("ati", "asva", "命令式 第二人稱 單數 中間", {"mood": "命令式", "person": "2", "number": "sg", "voice": "Ā"}),
    ("ati", "ayatu", "", {}),  # 佔位：不使用
]
_VERB_FROM_3SG = [v for v in _VERB_FROM_3SG if v[2]]

# 不規則或非主題變化的常見命令式（咒語中常見）
_IRREGULAR_VERBS: dict[str, list[tuple[str, str, dict]]] = {
    "kuru": [("kṛ", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "karotu": [("kṛ", "命令式 第三人稱 單數 主動", {"mood": "命令式", "person": "3", "number": "sg", "voice": "P"})],
    "jahi": [("han", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "hana": [("han", "命令式 第二人稱 單數 主動（主題化形式，梵語佛典常見）", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "dehi": [("dā", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "dhehi": [("dhā", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "bhava": [("bhū", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "bhavatu": [("bhū", "命令式 第三人稱 單數 主動", {"mood": "命令式", "person": "3", "number": "sg", "voice": "P"})],
    "astu": [("as", "命令式 第三人稱 單數 主動", {"mood": "命令式", "person": "3", "number": "sg", "voice": "P"})],
    "śṛṇu": [("śru", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
    "gaccha": [("gam", "命令式 第二人稱 單數 主動", {"mood": "命令式", "person": "2", "number": "sg", "voice": "P"})],
}

# 過去被動分詞 → 詞根（常見者）；其餘用規則推測
_PPP_ROOTS = {
    "gata": "gam", "buddha": "budh", "siddha": "sidh", "kṛta": "kṛ", "mukta": "muc",
    "hata": "han", "jita": "ji", "bhūta": "bhū", "sthita": "sthā", "dhṛta": "dhṛ",
    "śuddha": "śudh", "nata": "nam", "mata": "man", "yukta": "yuj", "dṛṣṭa": "dṛś",
    "śruta": "śru", "ukta": "vac", "datta": "dā", "hita": "dhā", "kṣata": "kṣan",
    "jāta": "jan", "hṛta": "hṛ", "vṛta": "vṛ", "uddhṛta": "hṛ", "rakṣita": "rakṣ",
    "pūjita": "pūj", "stuta": "stu", "dhauta": "dhāv", "baddha": "bandh", "labdha": "labh",
}

# 字首（upasarga）：拆解複合詞與連音時視為合法單位
UPASARGAS = {
    "sam": "共、全", "saṃ": "共、全", "pra": "向前", "vi": "分離、遍", "ā": "向、至",
    "abhi": "向、對", "anu": "隨", "upa": "近", "ni": "下", "nis": "出", "niḥ": "出",
    "ud": "上", "ut": "上", "ava": "下", "adhi": "上", "ati": "超", "pari": "周遍",
    "prati": "對、反", "apa": "離", "api": "亦", "su": "善", "dus": "惡", "duḥ": "惡",
}


@dataclass
class Analysis:
    """一個詞的一種可能解析。"""

    form: str  # 分析的形式（已還原為停頓形 pausa）
    stem: str  # 詞幹（名詞）或詞根（動詞，前加 √）
    pos: str  # 詞性：名詞、形容詞、動詞、分詞、不變詞、咒語用語、複合詞前段、字首
    grammar: str  # 屈折說明（中文）
    features: dict = field(default_factory=dict)
    en: str = ""  # 英文字義（MW 原文摘錄）
    zh: str = ""  # 中文簡釋（config/zh_glosses.yaml；可能為空）
    source: str = "mw"  # mantra-table / mw / rule
    confidence: float = 0.5
    note: str = ""

    def summary(self) -> str:
        zh = f"，{self.zh}" if self.zh else ""
        return f"{self.stem}（{self.pos}{('；' + self.grammar) if self.grammar else ''}{zh}）"

    def to_dict(self) -> dict:
        return {
            "form": self.form, "stem": self.stem, "pos": self.pos, "grammar": self.grammar,
            "features": self.features, "en": self.en, "zh": self.zh, "source": self.source,
            "confidence": round(self.confidence, 2), "note": self.note,
        }


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s).strip().lower()


def pausa_forms(form: str) -> list[tuple[str, str]]:
    """把句中連音後的詞尾還原成停頓形（pausa）候選：[(形式, 套用規則), …]。"""
    f = _nfc(form)
    out = [(f, "")]
    if f.endswith("o") and len(f) > 1:
        out.append((f[:-1] + "aḥ", "-o ← -aḥ（後接有聲音）"))
    if f.endswith("m"):
        out.append((f[:-1] + "ṃ", "-m ↔ -ṃ"))
    if f.endswith("ṃ"):
        out.append((f[:-1] + "m", "-ṃ ← -m（後接子音）"))
    if f[-1:] in ("s", "ś", "ṣ", "r"):
        out.append((f[:-1] + "ḥ", f"-{f[-1]} ← -ḥ"))
    if f.endswith("a") and len(f) > 2:
        out.append((f + "ḥ", "-a ← -aḥ（後接非 a 母音，visarga 脫落）"))
    if f.endswith("ā") and len(f) > 2:
        out.append((f + "ḥ", "-ā ← -āḥ（後接有聲音，visarga 脫落）"))
    for voiced, plain in (("d", "t"), ("g", "k"), ("b", "p"), ("ḍ", "ṭ")):
        if f.endswith(voiced):
            out.append((f[:-1] + plain, f"-{voiced} ← -{plain}（後接有聲音）"))
    if f.endswith("n") and len(f) > 2:
        out.append((f[:-1] + "t", "-n ← -t（後接鼻音）"))
    if f.endswith("h"):
        out.append((f[:-1] + "ḥ", "h → ḥ（拼寫正規化）"))
    return out


def _ending_variants(ending: str) -> set[str]:
    """詞尾的 ṇatva 變體（r/ṛ/ṣ 之後 n → ṇ）。"""
    out = {ending}
    if "n" in ending:
        out.add(ending.replace("n", "ṇ"))
    return out


class Analyzer:
    def __init__(
        self,
        lexicon: Lexicon | None,
        mantra_words: Path = CONFIG_DIR / "mantra_words.yaml",
        glosses: Path = CONFIG_DIR / "zh_glosses.yaml",
    ) -> None:
        self.lex = lexicon
        self.mantra_table: dict[str, tuple[str, dict]] = {}
        if mantra_words.exists():
            for key, info in (yaml.safe_load(mantra_words.read_text(encoding="utf-8")) or {}).items():
                for f in info.get("forms", [key]):
                    self.mantra_table[_nfc(f)] = (key, info)
        self.glosses: dict[str, str] = {}
        if glosses.exists():
            self.glosses = {_nfc(k): v for k, v in
                            (yaml.safe_load(glosses.read_text(encoding="utf-8")) or {}).items()}

    # ------------------------------------------------------------------
    def _entries(self, stem: str) -> tuple[Entry, ...]:
        return self.lex.lookup(stem) if self.lex else ()

    def _en(self, entries) -> str:
        """取最完整的字義（主詞條通常最長；專有名詞、參見條目較短）。"""
        good = [e.meaning for e in entries
                if e.meaning and not e.meaning.startswith(("&c.", "See ", "[cf.")) and "See " not in e.meaning[:40]]
        pool = good or [e.meaning for e in entries if e.meaning]
        return max(pool, key=len)[:200] if pool else ""

    def gloss(self, stem: str) -> str:
        return self.glosses.get(_nfc(stem.lstrip("√")), "")

    # ------------------------------------------------------------------
    @lru_cache(maxsize=50_000)
    def analyze(self, form: str) -> tuple[Analysis, ...]:
        """回傳所有可能的解析，依信心由高到低排序。"""
        results: list[Analysis] = []
        seen: set[tuple] = set()

        def add(a: Analysis) -> None:
            key = (a.stem, a.pos, a.grammar)
            if key not in seen:
                seen.add(key)
                results.append(a)

        raw = _nfc(form)
        for f, rule in pausa_forms(raw):
            # visarga 脫落只在特定環境發生，比其他停頓形還原更不可靠
            penalty = 0.0 if not rule else (0.15 if "visarga 脫落" in rule else 0.05)
            note = f"連音還原：{rule}" if rule else ""
            for a in self._analyze_pausa(f):
                a.confidence = max(0.05, a.confidence - penalty)
                a.form = f
                if note:
                    a.note = "；".join(x for x in (a.note, note) if x)
                add(a)
        results.sort(key=lambda a: -a.confidence)
        return tuple(results)

    def best(self, form: str) -> Analysis | None:
        r = self.analyze(form)
        return r[0] if r else None

    def is_word(self, form: str, min_conf: float = 0.3) -> bool:
        return any(a.confidence >= min_conf for a in self.analyze(form))

    # ------------------------------------------------------------------
    def _analyze_pausa(self, f: str) -> list[Analysis]:
        out: list[Analysis] = []
        # 1. 咒語用語
        if f in self.mantra_table:
            key, info = self.mantra_table[f]
            out.append(Analysis(
                form=f, stem=key, pos="咒語用語", grammar=f"{info.get('type', '')}"
                + (f"；{info['grammar']}" if info.get("grammar") else ""),
                features={"type": info.get("type", "")}, en=info.get("en", ""),
                zh=info.get("zh", ""), source="mantra-table", confidence=0.95,
                note="咒語用語，依傳統解釋，不硬套一般詞法"))
        if f in UPASARGAS:
            out.append(Analysis(form=f, stem=f, pos="字首", grammar="動詞／名詞字首（upasarga）",
                                zh=UPASARGAS[f], source="rule", confidence=0.6))
        if not self.lex:
            return out
        entries = self._entries(f)
        # 2. 不變詞
        ind = [e for e in entries if e.is_indeclinable]
        if ind:
            out.append(Analysis(form=f, stem=f, pos="不變詞", grammar="不變詞（indeclinable）",
                                en=self._en(ind), zh=self.gloss(f), source="mw", confidence=0.8))
        # 3. 名詞／形容詞
        out.extend(self._nominal(f))
        # 4. 動詞
        out.extend(self._verbal(f))
        # 6. 複合詞前段（無詞尾的詞幹）
        noun_entries = [e for e in entries if e.genders]
        if noun_entries:
            out.append(Analysis(
                form=f, stem=f, pos="複合詞前段", grammar="詞幹（無格尾），用於複合詞前段",
                en=self._en(noun_entries), zh=self.gloss(f), source="mw", confidence=0.45))
        return out

    def _nominal(self, f: str) -> list[Analysis]:
        """名詞／形容詞／分詞。同一詞幹的各種性別、格、數合併成一筆。"""
        groups: dict[str, dict] = {}
        for stem_end, gender, ending, cells in _NOMINAL:
            for ev in _ending_variants(ending):
                if not f.endswith(ev):
                    continue
                stem = f[: len(f) - len(ev)] + stem_end
                # 過短的子音詞幹多半是誤配（如 gate → gat）
                if len(stem) < 2 or (stem_end[-1] not in "aāiīuūṛ" and len(stem) < 5):
                    continue
                matched, fem_note = self._stem_gender(stem, gender, stem_end)
                if not matched:
                    continue
                g = groups.setdefault(stem, {"cells": [], "entries": [], "notes": []})
                for c, n in cells:
                    if (gender, c, n) not in g["cells"]:
                        g["cells"].append((gender, c, n))
                g["entries"].extend(e for e in matched if e not in g["entries"])
                if fem_note and fem_note not in g["notes"]:
                    g["notes"].append(fem_note)
        out: list[Analysis] = []
        for stem, g in groups.items():
            entries = g["entries"]
            ppp = self._ppp_root(stem)
            is_adj = any(len(e.genders) == 3 for e in entries)
            pos = "分詞" if ppp else ("形容詞" if is_adj else "名詞")
            by_gender: dict[str, list[str]] = {}
            for gender, c, n in g["cells"]:
                by_gender.setdefault(gender, []).append(f"{CASES[c]}{NUMBERS[n]}")
            grammar = "；".join(f"{GENDERS[k]} {'、'.join(v)}" for k, v in by_gender.items())
            if ppp:
                grammar = f"√{ppp[0]} 過去被動分詞，{grammar}"
            zh = self.gloss(stem) or (self.gloss(stem[:-1] + "a") if stem[-1] in "āī" else "")
            sg = any(n == "sg" for _, _, n in g["cells"])
            conf = 0.55 + (0.1 if sg else 0) + (0.1 if zh else 0) + (0.05 if ppp else 0)
            notes = list(g["notes"])
            if any(c == "voc" for _, c, _ in g["cells"]):
                notes.append("咒語中呼格（vocative）很常見")
            if ppp and ppp[1]:
                notes.append(ppp[1])
            out.append(Analysis(
                form=f, stem=stem, pos=pos, grammar=grammar,
                features={"cells": [f"{gd}.{c}.{n}" for gd, c, n in g["cells"]],
                          **({"root": ppp[0]} if ppp else {})},
                en=self._en(entries), zh=zh, source="mw", confidence=min(conf, 0.85),
                note="；".join(notes)))
        return out

    def _stem_gender(self, stem: str, gender: str, stem_end: str):
        """詞幹在 MW 中存在且性別相符 → (詞條, 附註)；否則 ((), "")。"""
        entries = [e for e in self._entries(stem) if gender in e.genders]
        if entries:
            return entries, ""
        # 陰性 -ā / -ī 由 -a 形容詞衍生（gatā ← gata）
        if gender == "f" and stem_end in _FEM_DERIVED and stem.endswith(stem_end):
            base = stem[:-1] + _FEM_DERIVED[stem_end]
            adj = [e for e in self._entries(base)
                   if "f" in e.genders and (not e.fem_stems or stem_end in e.fem_stems)]
            if adj:
                return adj, f"陰性詞幹 {stem} 由 {base} 衍生"
        return (), ""

    def _ppp_root(self, stem: str):
        """過去被動分詞 → (詞根, 說明, 是否來自對照表)。"""
        if stem.endswith("ā"):
            stem = stem[:-1] + "a"
        if stem in _PPP_ROOTS:
            return _PPP_ROOTS[stem], "", True
        # 帶字首：saṃgata → sam + gata
        if self.lex:
            for e in self._entries(stem):
                parts = e.parts
                if len(parts) >= 2 and parts[-1] in _PPP_ROOTS:
                    return _PPP_ROOTS[parts[-1]], f"字首 {'+'.join(parts[:-1])} + {parts[-1]}", True
        return None

    def _verbal(self, f: str) -> list[Analysis]:
        out: list[Analysis] = []
        for root, desc, feats in _IRREGULAR_VERBS.get(f, []):
            out.append(Analysis(form=f, stem=f"√{root}", pos="動詞", grammar=desc, features=feats,
                                en=self._en(self._entries(root)), zh=self.gloss(root),
                                source="rule", confidence=0.75))
        if not self.lex:
            return out
        for end3, new_end, desc, feats in _VERB_FROM_3SG:
            if not f.endswith(new_end):
                continue
            third = f[: len(f) - len(new_end)] + end3
            rows = self.lex.verb_forms(third)
            if any(r[1] for r in rows):  # 有類別資訊者優先，去掉名動詞等雜訊
                rows = tuple(r for r in rows if r[1])
            rows = tuple(r for r in rows if any(e.is_root for e in self._entries(r[0])))
            for root, cls, voice in rows:
                if feats.get("voice") and voice and feats["voice"] != voice and new_end != "a":
                    continue
                cls_txt = f"第 {cls} 類" if cls else ""
                out.append(Analysis(
                    form=f, stem=f"√{root}", pos="動詞",
                    grammar=f"{desc}（{cls_txt}{'，' if cls_txt else ''}MW 現在式 {third}）",
                    features={**feats, "root": root, "class": cls},
                    en=self._en(self._entries(root)), zh=self.gloss(root), source="mw",
                    confidence=0.65 if new_end != "ati" else 0.7))
        return out


@lru_cache(maxsize=1)
def default_analyzer() -> Analyzer:
    from .lexicon import MW_DB, default_lexicon

    return Analyzer(default_lexicon() if MW_DB.exists() else None)
