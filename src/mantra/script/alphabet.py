"""梵語字母依發音部位（sthāna）與發音方法排列的對照表，給「字母對照表」頁面使用。"""

from __future__ import annotations

# (代號, 中文, 梵語名稱, 說明)
PLACES = [
    ("kanthya", "喉音", "kaṇṭhya", "舌根抵軟顎；a、h 在喉部"),
    ("talavya", "顎音", "tālavya", "舌面抵硬顎"),
    ("murdhanya", "捲舌音", "mūrdhanya", "舌尖向上捲，抵硬顎前部"),
    ("dantya", "齒音", "dantya", "舌尖抵上齒背"),
    ("osthya", "唇音", "oṣṭhya", "上下唇"),
]

# (代號, 標題, 說明)
COLUMNS = [
    ("vl", "無聲", "不送氣"),
    ("vla", "無聲", "送氣"),
    ("vd", "有聲", "不送氣"),
    ("vda", "有聲", "送氣"),
    ("nas", "鼻音", ""),
    ("semi", "半母音", ""),
    ("fric", "擦音", "噝音・h"),
    ("short", "母音", "短"),
    ("long", "母音", "長"),
]

GRID = {
    "kanthya": {"vl": "k", "vla": "kh", "vd": "g", "vda": "gh", "nas": "ṅ", "fric": "h", "short": "a", "long": "ā"},
    "talavya": {"vl": "c", "vla": "ch", "vd": "j", "vda": "jh", "nas": "ñ", "semi": "y", "fric": "ś", "short": "i", "long": "ī"},
    "murdhanya": {"vl": "ṭ", "vla": "ṭh", "vd": "ḍ", "vda": "ḍh", "nas": "ṇ", "semi": "r", "fric": "ṣ", "short": "ṛ", "long": "ṝ"},
    "dantya": {"vl": "t", "vla": "th", "vd": "d", "vda": "dh", "nas": "n", "semi": "l", "fric": "s", "short": "ḷ", "long": "ḹ"},
    "osthya": {"vl": "p", "vla": "ph", "vd": "b", "vda": "bh", "nas": "m", "semi": "v", "short": "u", "long": "ū"},
}

# 複合母音與附加記號：(IAST, 部位說明)
EXTRA = [
    ("e", "喉＋顎（kaṇṭha-tālavya）"),
    ("ai", "喉＋顎（kaṇṭha-tālavya）"),
    ("o", "喉＋唇（kaṇṭhoṣṭhya）"),
    ("au", "喉＋唇（kaṇṭhoṣṭhya）"),
    ("ṃ", "隨韻 anusvāra（鼻音化）"),
    ("ḥ", "止聲 visarga（送氣）"),
    ("m̐", "抑揚鼻音 candrabindu"),
]

VOWELS = {"a", "ā", "i", "ī", "u", "ū", "ṛ", "ṝ", "ḷ", "ḹ", "e", "ai", "o", "au"}


def display_form(letter: str) -> str:
    """天城體、悉曇體顯示用：子音附 a（ka），ṃ、ḥ 附在 a 上（aṃ、aḥ），母音照原樣。"""
    if letter in VOWELS:
        return letter
    if letter in ("ṃ", "ḥ", "m̐"):
        return "a" + letter
    return letter + "a"


def all_letters() -> list[str]:
    out = [GRID[p][c] for p, *_ in PLACES for c, *_ in COLUMNS if c in GRID[p]]
    return out + [x for x, _ in EXTRA]
