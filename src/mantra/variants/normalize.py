"""漢字 → 音類（依《廣韻》中古音簡化），用來比較換字的咒語版本。

同一個梵音常用不同漢字（莎訶／娑婆訶／薩婆訶／娑嚩賀）。字形不同，但中古音相近。
這裡把每個字的《廣韻》音韻地位（如「心開一歌平」）簡化成：

- 聲類：依發音部位與方法分組，清濁合併（端透定 → T）
- 主元音類：a、e、i、o、u、ai、au
- 韻尾：-ng、-n、-m、入聲 -k、-t、-p，或無韻尾

音類代碼例：莎、娑 → Sa；薩 → Sat；婆 → Pa；訶、賀 → Ha。

讀音查詢順序：
1. 《廣韻》（data/phonology/guangyun.tsv）
2. 人工異體表（config/char_variants.yaml），例如 毘 → 毗、馱 → 駝；也可寫切身字
3. 偏旁拆解（data/phonology/phonetic_components.tsv）：口、亻、扌 加聲旁的音譯字，
   取聲旁讀音（嚩 = 口 + 縛、唎 = 口 + 利、儞 = 亻 + 爾）
查不到的字代碼為「?字」，只與同一個字相同。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from mantra.paths import CONFIG_DIR, PHONOLOGY_DIR

# 聲母 → 聲類
INITIAL_CLASS = {
    **dict.fromkeys("幫滂並", "P"), "明": "M",
    **dict.fromkeys("端透定知徹澄", "T"), **dict.fromkeys("泥孃", "N"),
    **dict.fromkeys("精清從", "TS"), **dict.fromkeys("心邪", "S"),
    **dict.fromkeys("莊初崇章昌常船", "C"), **dict.fromkeys("生書俟", "Ś"),
    "日": "J",
    **dict.fromkeys("見溪羣", "K"), "疑": "NG",
    **dict.fromkeys("曉匣", "H"),
    "影": "0", **dict.fromkeys("以云", "Y"),
    "來": "L",
}

# 聲類之間的相似度（未列出者為 0）
_INITIAL_SIM = {
    frozenset({"P", "M"}): 0.3, frozenset({"T", "N"}): 0.3, frozenset({"TS", "S"}): 0.5,
    frozenset({"TS", "C"}): 0.6, frozenset({"C", "Ś"}): 0.4, frozenset({"S", "Ś"}): 0.7,
    frozenset({"TS", "T"}): 0.3, frozenset({"C", "T"}): 0.4, frozenset({"K", "NG"}): 0.3,
    frozenset({"K", "H"}): 0.4, frozenset({"H", "0"}): 0.5, frozenset({"0", "Y"}): 0.6,
    frozenset({"L", "N"}): 0.3, frozenset({"J", "N"}): 0.4, frozenset({"J", "C"}): 0.4,
    frozenset({"J", "Y"}): 0.3, frozenset({"NG", "0"}): 0.3, frozenset({"M", "N"}): 0.2,
}

# 韻（平聲代表字）→（主元音類, 韻尾）。入聲韻在資料中以相配的陽聲韻表示，另外改韻尾。
RHYME_CLASS = {
    "東": ("u", "ng"), "冬": ("u", "ng"), "鍾": ("u", "ng"), "江": ("o", "ng"),
    "陽": ("a", "ng"), "唐": ("a", "ng"), "庚": ("a", "ng"), "耕": ("e", "ng"),
    "清": ("e", "ng"), "青": ("e", "ng"), "蒸": ("i", "ng"), "登": ("e", "ng"),
    "真": ("i", "n"), "臻": ("i", "n"), "諄": ("u", "n"), "文": ("u", "n"), "殷": ("i", "n"),
    "元": ("a", "n"), "魂": ("u", "n"), "痕": ("e", "n"), "寒": ("a", "n"), "桓": ("a", "n"),
    "刪": ("a", "n"), "山": ("a", "n"), "先": ("e", "n"), "仙": ("e", "n"),
    "侵": ("i", "m"), "覃": ("a", "m"), "談": ("a", "m"), "咸": ("a", "m"), "銜": ("a", "m"),
    "鹽": ("e", "m"), "添": ("e", "m"), "嚴": ("a", "m"), "凡": ("a", "m"),
    "歌": ("a", ""), "戈": ("a", ""), "麻": ("a", ""),
    "支": ("i", ""), "脂": ("i", ""), "之": ("i", ""), "微": ("i", ""),
    "齊": ("e", ""), "祭": ("e", ""), "廢": ("e", ""),
    "魚": ("o", ""), "虞": ("u", ""), "模": ("u", ""),
    "佳": ("ai", ""), "皆": ("ai", ""), "夬": ("ai", ""), "灰": ("ai", ""), "咍": ("ai", ""),
    "泰": ("ai", ""),
    "蕭": ("au", ""), "宵": ("au", ""), "肴": ("au", ""), "豪": ("au", ""),
    "尤": ("u", ""), "侯": ("u", ""), "幽": ("u", ""),
}
_ENTERING_CODA = {"ng": "k", "n": "t", "m": "p"}

_VOWEL_SIM = {
    frozenset({"a", "ai"}): 0.5, frozenset({"a", "au"}): 0.5, frozenset({"e", "i"}): 0.6,
    frozenset({"o", "u"}): 0.7, frozenset({"e", "ai"}): 0.5, frozenset({"a", "o"}): 0.3,
    frozenset({"a", "e"}): 0.3, frozenset({"o", "au"}): 0.5, frozenset({"u", "au"}): 0.3,
}
_CODA_SIM = {
    frozenset({"ng", "n"}): 0.5, frozenset({"n", "m"}): 0.5, frozenset({"ng", "m"}): 0.4,
    frozenset({"k", "t"}): 0.6, frozenset({"t", "p"}): 0.6, frozenset({"k", "p"}): 0.5,
    frozenset({"", "k"}): 0.4, frozenset({"", "t"}): 0.4, frozenset({"", "p"}): 0.4,
    frozenset({"", "ng"}): 0.3, frozenset({"", "n"}): 0.3, frozenset({"", "m"}): 0.3,
    frozenset({"ng", "k"}): 0.3, frozenset({"n", "t"}): 0.3, frozenset({"m", "p"}): 0.3,
}


@dataclass(frozen=True)
class MCReading:
    """一個中古音讀法。"""

    position: str  # 音韻地位原文，如「心開一歌平」
    initial: str  # 聲母，如「心」
    rounded: bool  # 合口
    division: str  # 等，如「一」「三A」
    rhyme: str  # 韻，如「歌」
    tone: str  # 平上去入
    via: str = ""  # 經由哪個字取得讀音（異體或聲旁），空字串表示本字

    @property
    def initial_class(self) -> str:
        return INITIAL_CLASS.get(self.initial, "?")

    @property
    def vowel(self) -> str:
        return RHYME_CLASS.get(self.rhyme, ("?", ""))[0]

    @property
    def coda(self) -> str:
        coda = RHYME_CLASS.get(self.rhyme, ("?", ""))[1]
        return _ENTERING_CODA.get(coda, coda) if self.tone == "入" else coda

    @property
    def code(self) -> str:
        return f"{self.initial_class}{self.vowel}{self.coda}"


def parse_position(pos: str, via: str = "") -> MCReading:
    initial, rest = pos[0], pos[1:]
    rounded = rest.startswith("合")
    if rest[:1] in ("開", "合"):
        rest = rest[1:]
    return MCReading(pos, initial, rounded, rest[:-2], rest[-2], rest[-1], via)


def _read_tsv(path: Path) -> list[list[str]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            rows.append(line.split("\t"))
    return rows


class Phonology:
    def __init__(self, phonology_dir: Path | None = None, variants_file: Path | None = None) -> None:
        d = phonology_dir or PHONOLOGY_DIR
        self.guangyun = {r[0]: r[1].split(";") for r in _read_tsv(d / "guangyun.tsv")}
        if not self.guangyun:
            raise FileNotFoundError(
                f"找不到中古音資料 {d / 'guangyun.tsv'}，請執行 python scripts/build_phonology.py"
            )
        self.components = {r[0]: r[1] for r in _read_tsv(d / "phonetic_components.tsv")}
        vf = variants_file or CONFIG_DIR / "char_variants.yaml"
        self.variants: dict = (yaml.safe_load(vf.read_text(encoding="utf-8")) or {}) if vf.exists() else {}

    @lru_cache(maxsize=None)
    def readings(self, ch: str) -> tuple[MCReading, ...]:
        if ch in self.guangyun:
            return tuple(parse_position(p) for p in self.guangyun[ch])
        v = self.variants.get(ch)
        if isinstance(v, str) and v in self.guangyun:
            return tuple(parse_position(p, via=v) for p in self.guangyun[v])
        if isinstance(v, dict) and "切身" in v:
            # 切身字：取第一字的聲母、第二字的韻（如 𭔞 = 寧 + 也）
            a, b = v["切身"]
            ra, rb = self.readings(a), self.readings(b)
            if ra and rb:
                x, y = ra[0], rb[0]
                pos = f"{x.initial}{'合' if y.rounded else '開'}{y.division}{y.rhyme}{y.tone}"
                return (parse_position(pos, via=f"{a}{b}切身"),)
        comp = self.components.get(ch)
        if comp:
            return tuple(parse_position(p, via=comp) for p in self.guangyun[comp])
        return ()

    def codes(self, ch: str) -> tuple[str, ...]:
        rs = self.readings(ch)
        if not rs:
            return (f"?{ch}",)
        out: list[str] = []
        for r in rs:
            if r.code not in out:
                out.append(r.code)
        return tuple(out)

    def code(self, ch: str) -> str:
        """主要音類代碼（多音字取第一個讀法）。"""
        return self.codes(ch)[0]

    @lru_cache(maxsize=200_000)
    def similarity(self, a: str, b: str) -> float:
        """兩個字的語音相似度 0–1。多音字取最接近的一對讀法。"""
        if a == b:
            return 1.0
        ra, rb = self.readings(a), self.readings(b)
        if not ra or not rb:
            return 0.0
        best = 0.0
        for x in ra:
            for y in rb:
                best = max(best, reading_similarity(x, y))
        return best


def _pair(table: dict, x: str, y: str) -> float:
    return 1.0 if x == y else table.get(frozenset({x, y}), 0.0)


def reading_similarity(x: MCReading, y: MCReading) -> float:
    return round(
        0.5 * _pair(_INITIAL_SIM, x.initial_class, y.initial_class)
        + 0.35 * _pair(_VOWEL_SIM, x.vowel, y.vowel)
        + 0.15 * _pair(_CODA_SIM, x.coda, y.coda),
        4,
    )


@lru_cache(maxsize=1)
def default_phonology() -> Phonology:
    return Phonology()
