"""IAST 正規化、切成音素、再組成音節。

音節切分規則（梵語傳統）：
- 每個母音是一個音節的核心；ṃ、ḥ、m̐ 附在前一個母音後面。
- 兩個母音之間只有一個子音：歸下一個音節（pā-ra）。
- 兩個以上子音：第一個歸前一個音節，其餘歸下一個（pad-me、tad-ya-thā、man-tra）。
- 例外：恰好兩個子音且是「塞音＋r」時，整組歸下一個音節（na-tra、va-jra、pu-tra），
  符合漢譯「怛囉(二合)」「日囉(二合)」的讀法。
- 詞首子音歸第一音節，詞尾子音歸最後音節（phaṭ）。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

VOWELS = ["ai", "au", "a", "ā", "i", "ī", "u", "ū", "ṛ", "ṝ", "ḷ", "ḹ", "e", "o"]
CONSONANTS = [
    "kh", "gh", "ch", "jh", "ṭh", "ḍh", "th", "dh", "ph", "bh",
    "k", "g", "ṅ", "c", "j", "ñ", "ṭ", "ḍ", "ṇ", "t", "d", "n",
    "p", "b", "m", "y", "r", "l", "v", "ś", "ṣ", "s", "h",
]
CANDRABINDU = "m̐"
_STOPS = {
    "k", "kh", "g", "gh", "c", "ch", "j", "jh", "ṭ", "ṭh", "ḍ", "ḍh",
    "t", "th", "d", "dh", "p", "ph", "b", "bh",
}
MODIFIERS = ["ṃ", "ḥ", CANDRABINDU]

# 由長到短比對，才不會把 kh 拆成 k + h、ai 拆成 a + i
_UNITS = sorted(VOWELS + CONSONANTS + MODIFIERS, key=len, reverse=True)

# 常見的非標準寫法 → 標準 IAST
_REPLACEMENTS = [
    ("ṁ", "ṃ"),  # ISO 15919 的 anusvāra
    ("ṟ", "r"),
    ("r̥̄", "ṝ"), ("r̥", "ṛ"), ("l̥̄", "ḹ"), ("l̥", "ḷ"),  # ISO 15919 母音 r、l
    ("ē", "e"), ("ō", "o"),
    ("’", "'"), ("‘", "'"),
]


def normalize(text: str) -> str:
    """轉成 NFC、小寫，並把常見異體換成標準 IAST。"""
    t = unicodedata.normalize("NFC", text).lower()
    for a, b in _REPLACEMENTS:
        t = t.replace(unicodedata.normalize("NFC", a), b)
    return t


@dataclass
class Phoneme:
    text: str
    kind: str  # V 母音、C 子音、M 鼻化／止音記號、O 其他（空白、標點）


def tokenize(text: str) -> list[Phoneme]:
    t = normalize(text)
    out: list[Phoneme] = []
    i = 0
    while i < len(t):
        for u in _UNITS:
            if t.startswith(u, i):
                kind = "V" if u in VOWELS else "C" if u in CONSONANTS else "M"
                out.append(Phoneme(u, kind))
                i += len(u)
                break
        else:
            out.append(Phoneme(t[i], "O"))
            i += 1
    return out


@dataclass
class Syllable:
    onset: list[str] = field(default_factory=list)  # 聲母（可為複輔音）
    vowel: str = ""
    coda: list[str] = field(default_factory=list)  # 尾音：子音或 ṃ、ḥ

    @property
    def text(self) -> str:
        return "".join(self.onset) + self.vowel + "".join(self.coda)


def _syllabify_word(phs: list[Phoneme]) -> list[Syllable]:
    nuclei = [i for i, p in enumerate(phs) if p.kind == "V"]
    if not nuclei:  # 只有子音（例如單獨的 ṃ 或縮寫），整個當一個音節
        return [Syllable(onset=[p.text for p in phs if p.kind == "C"],
                         coda=[p.text for p in phs if p.kind == "M"])] if phs else []
    syls = [Syllable(vowel=phs[i].text) for i in nuclei]
    syls[0].onset = [p.text for p in phs[: nuclei[0]] if p.kind == "C"]
    for k, vi in enumerate(nuclei):
        nxt = nuclei[k + 1] if k + 1 < len(nuclei) else len(phs)
        between = phs[vi + 1: nxt]
        mods = []
        while between and between[0].kind == "M":
            mods.append(between.pop(0).text)
        cons = [p.text for p in between if p.kind == "C"]
        tail_mods = [p.text for p in between if p.kind == "M"]
        syls[k].coda = mods
        if k + 1 == len(nuclei):  # 詞尾
            syls[k].coda += cons + tail_mods
        elif len(cons) <= 1 or (len(cons) == 2 and cons[0] in _STOPS and cons[1] == "r"):
            syls[k + 1].onset = cons
        else:
            syls[k].coda.append(cons[0])
            syls[k + 1].onset = cons[1:]
    return syls


def split_words(text: str) -> list[str]:
    """以空白、連字號與標點分詞（保留詞內的 ' 撇號作為 avagraha）。"""
    return [w for w in re.split(r"[\s\-–—|।॥,.;:!?/]+", normalize(text)) if w]


def syllabify(text: str) -> list[list[Syllable]]:
    """回傳每個詞的音節列表。"""
    out = []
    for w in split_words(text):
        phs = [p for p in tokenize(w) if p.kind != "O"]
        out.append(_syllabify_word(phs))
    return out


def syllable_string(text: str) -> str:
    """'pāragate' → 'pā ra ga te'；詞與詞之間以「 / 」分開。"""
    return " / ".join(" ".join(s.text for s in w) for w in syllabify(text))
