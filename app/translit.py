"""IAST → 天城體、悉曇體、注音。

天城體與悉曇體（Unicode U+11580–U+115FF）字母順序相同，共用一套斷字規則。
注音沒有通行標準，本檔的規則是草案，集中在 ZHUYIN_CONSONANTS / ZHUYIN_VOWELS 方便調整。
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

VOWELS = ["ai", "au", "ā", "ī", "ū", "ṝ", "ḹ", "a", "i", "u", "ṛ", "ḷ", "e", "o"]
CONSONANTS = ["kh", "gh", "ch", "jh", "ṭh", "ḍh", "th", "dh", "ph", "bh",
              "k", "g", "ṅ", "c", "j", "ñ", "ṭ", "ḍ", "ṇ", "t", "d", "n", "p", "b", "m",
              "y", "r", "l", "v", "ś", "ṣ", "s", "h"]
ORDER = ["k", "kh", "g", "gh", "ṅ", "c", "ch", "j", "jh", "ñ", "ṭ", "ṭh", "ḍ", "ḍh", "ṇ",
         "t", "th", "d", "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "ś", "ṣ", "s", "h"]


@dataclass
class Tok:
    kind: str  # c 子音 / v 母音 / m 隨韻或止聲 / x 其他
    val: str


def tokenize(s: str) -> list[Tok]:
    s = unicodedata.normalize("NFC", s).lower()
    out: list[Tok] = []
    i = 0
    while i < len(s):
        v = next((v for v in VOWELS if s.startswith(v, i)), None)
        if v:
            out.append(Tok("v", v)); i += len(v); continue
        c = next((c for c in CONSONANTS if s.startswith(c, i)), None)
        if c:
            out.append(Tok("c", c)); i += len(c); continue
        ch = s[i]
        out.append(Tok("m", ch) if ch in "ṃḥ" else Tok("x", ch))
        i += 1
    return out


DEV_CONS = dict(zip(ORDER, "क ख ग घ ङ च छ ज झ ञ ट ठ ड ढ ण त थ द ध न प फ ब भ म य र ल व श ष स ह".split()))
DEV_VOW = dict(zip("a ā i ī u ū ṛ ṝ ḷ ḹ e ai o au".split(), "अ आ इ ई उ ऊ ऋ ॠ ऌ ॡ ए ऐ ओ औ".split()))
DEV_SIGN = dict(zip("ā i ī u ū ṛ ṝ ḷ ḹ e ai o au".split(), "ा ि ी ु ू ृ ॄ ॢ ॣ े ै ो ौ".split()))
DEV_MARK = {"ṃ": "ं", "ḥ": "ः", "virama": "्"}

SID_CONS = {c: chr(0x1158E + i) for i, c in enumerate(ORDER)}
SID_VOW = {v: chr(0x11580 + i) for i, v in enumerate("a ā i ī u ū ṛ ṝ ḷ ḹ e ai o au".split())}
SID_SIGN = {v: chr(cp) for v, cp in zip("ā i ī u ū ṛ ṝ e ai o au".split(),
                                        [0x115AF, 0x115B0, 0x115B1, 0x115B2, 0x115B3, 0x115B4, 0x115B5,
                                         0x115B8, 0x115B9, 0x115BA, 0x115BB])}
SID_MARK = {"ṃ": chr(0x115BD), "ḥ": chr(0x115BE), "virama": chr(0x115BF)}

SCRIPTS = {"deva": (DEV_CONS, DEV_VOW, DEV_SIGN, DEV_MARK), "siddham": (SID_CONS, SID_VOW, SID_SIGN, SID_MARK)}


def to_indic(text: str, script: str = "deva") -> str:
    cons, vow, sign, mark = SCRIPTS[script]
    toks = tokenize(text)
    out: list[str] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.kind == "c":
            out.append(cons[t.val])
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            if nxt and nxt.kind == "v":
                if nxt.val != "a":
                    out.append(sign.get(nxt.val, ""))
                i += 1
            else:
                out.append(mark["virama"])
        elif t.kind == "v":
            out.append(vow[t.val])
        elif t.kind == "m":
            out.append(mark[t.val])
        elif t.val not in "-":
            out.append(t.val)
        i += 1
    return "".join(out)


# ---- 注音（草案）----
ZHUYIN_CONSONANTS = {
    "k": "ㄍ", "kh": "ㄎ", "g": "ㄍ", "gh": "ㄎ", "ṅ": "ㄫ", "c": "ㄐ", "ch": "ㄑ", "j": "ㄐ", "jh": "ㄑ", "ñ": "ㄋ",
    "ṭ": "ㄉ", "ṭh": "ㄊ", "ḍ": "ㄉ", "ḍh": "ㄊ", "ṇ": "ㄋ", "t": "ㄉ", "th": "ㄊ", "d": "ㄉ", "dh": "ㄊ", "n": "ㄋ",
    "p": "ㄅ", "ph": "ㄆ", "b": "ㄅ", "bh": "ㄆ", "m": "ㄇ", "y": "ㄧ", "r": "ㄖ", "l": "ㄌ", "v": "ㄨ",
    "ś": "ㄒ", "ṣ": "ㄕ", "s": "ㄙ", "h": "ㄏ",
}
ZHUYIN_VOWELS = {"a": "ㄚ", "ā": "ㄚー", "i": "ㄧ", "ī": "ㄧー", "u": "ㄨ", "ū": "ㄨー", "ṛ": "ㄖ", "ṝ": "ㄖー",
                 "ḷ": "ㄌ", "ḹ": "ㄌー", "e": "ㄝ", "ai": "ㄞ", "o": "ㄛ", "au": "ㄠ"}
_LIQUID = "yrvl"
_NOT_STOP = "yrvlṅñṇnmśṣsh"


def _zhuyin_word(word: str) -> str:
    syl: list[str] = []
    pend: list[str] = []
    Z = ZHUYIN_CONSONANTS

    def flush():
        nonlocal pend
        if pend:
            z = "".join(Z[c] for c in pend)
            if syl:
                syl[-1] += z
            else:
                syl.append(z)
            pend = []

    for t in tokenize(word):
        if t.kind == "c":
            pend.append(t.val)
        elif t.kind == "v":
            onset = pend
            # 子音群：第一個子音歸前一音節（塞音＋流音則整組當聲母）
            keep = len(pend) == 2 and pend[1] in _LIQUID and pend[0] not in _NOT_STOP
            if len(pend) >= 2 and syl and not keep:
                syl[-1] += Z[pend[0]]
                onset = pend[1:]
            z = "".join(Z[c] for c in onset)
            if len(onset) == 1 and ((onset[0] == "y" and t.val.startswith("i")) or (onset[0] == "v" and t.val.startswith("u"))):
                z = ""
            syl.append(z + ZHUYIN_VOWELS[t.val])
            pend = []
        elif t.kind == "m":
            flush()
            z = "ㄇ" if t.val == "ṃ" else "ㄏ"
            if syl:
                syl[-1] += z
            else:
                syl.append(z)
        else:
            flush()
    flush()
    return " ".join(syl)


def to_zhuyin(text: str) -> str:
    return "　".join(_zhuyin_word(w) for w in text.split() if w.strip("-"))


def transliterate(iast: str) -> dict[str, str]:
    clean = iast.strip().strip("-")
    return {"iast": iast, "deva": to_indic(clean, "deva"), "siddham": to_indic(clean, "siddham"), "zhuyin": to_zhuyin(clean)}
