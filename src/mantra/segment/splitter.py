"""咒語分句。

分句依據（依優先順序）：
1. 原文的句數夾注：(一)、(二)…（也處理「引七」這種音註和句數寫在一起的情形）
2. 標點（CBETA 新式標點，非原典所有，可信度較低）
3. 咒語結構詞：南無／曩謨…之前、唵之前、怛姪他／怛你也他…前後、娑婆訶／莎訶…之後；
   太長的句子再依字數平均切開
使用者也可以用「|」手動指定切點（basis = manual）。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from mantra.cbeta.models import (
    CHAR, GAIJI, NOTE, NOTE_COMMENT, NOTE_NUMBER, PUNCT, Paragraph, classify_note, split_note_number,
)

# 句間標點（引號、書名號不算）
BREAK_PUNCT = set("　，。、；：！？ ")
QUOTES = set("「」『』《》〈〉（）")

# 句首結構詞
HEAD_WORDS = ["南無", "南謨", "曩謨", "曩莫", "娜謨", "那謨", "納慕", "那莫"]
# 種子字：自成一句（oṃ、hūṃ）
SEED_WORDS = ["唵", "吽", "泮吒", "發吒"]
# 「即說咒曰」後常見的 tadyathā
TADYATHA = ["怛姪他", "怛姪哆", "怛你也他", "怛儞也他", "怛地也他", "哆地夜他", "怛𭔞他", "跢姪他"]
# 句尾結構詞（svāhā）
TAIL_WORDS = ["娑婆訶", "莎婆訶", "薩婆訶", "娑嚩賀", "薩嚩賀", "莎嚩賀", "娑縛賀", "莎訶", "娑訶", "沙婆訶"]

DEFAULT_MAX_LEN = 8  # 依結構詞切完後，超過這個字數的句子再平均切開


@dataclass
class Unit:
    """一個漢字（一個音節），附帶緊跟在後面的音註。"""

    char: str
    notes: list[str] = field(default_factory=list)  # 引、二合、蘇紇反…
    lb: str = ""
    gaiji: str = ""  # 缺字代碼

    @property
    def text(self) -> str:
        return self.char + "".join(f"({n})" for n in self.notes)

    def to_dict(self) -> dict:
        d = {"char": self.char}
        if self.notes:
            d["notes"] = self.notes
        if self.lb:
            d["lb"] = self.lb
        if self.gaiji:
            d["gaiji"] = self.gaiji
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Unit":
        return cls(d["char"], list(d.get("notes", [])), d.get("lb", ""), d.get("gaiji", ""))


@dataclass
class Segment:
    index: int  # 從 1 起算
    units: list[Unit]
    label: str = ""  # 原文句數，如「一」
    basis: str = ""  # number / punct / structure / length / manual / whole
    comments: list[str] = field(default_factory=list)  # 說明性夾注

    @property
    def hanzi(self) -> str:
        return "".join(u.char for u in self.units)

    @property
    def text(self) -> str:
        return "".join(u.text for u in self.units)

    @property
    def notes(self) -> list[str]:
        return [n for u in self.units for n in u.notes]

    @property
    def lb(self) -> str:
        return next((u.lb for u in self.units if u.lb), "")


@dataclass
class _Parsed:
    units: list[Unit]
    numbers: dict[int, str]  # 在第 i 個字之後有句數
    puncts: set[int]  # 在第 i 個字之後有標點
    comments: dict[int, list[str]]  # 附在第 i 個字之後的說明
    token_index: list[int] = field(default_factory=list)  # 第 i 個字在段落記號中的位置


def _add_note(p: _Parsed, text: str, kind: str) -> None:
    last = len(p.units) - 1
    if kind == NOTE_NUMBER:
        if last >= 0:
            p.numbers[last] = text.rstrip("句")
        return
    phon, num = split_note_number(text)
    if num and last >= 0:
        p.numbers[last] = num
        text = phon
    if kind == NOTE_COMMENT:
        p.comments.setdefault(last, []).append(text)
    elif last >= 0:
        p.units[last].notes.append(text)


def parse_paragraph(par: Paragraph) -> _Parsed:
    p = _Parsed([], {}, set(), {})
    for k, t in enumerate(par.tokens):
        if t.kind in (CHAR, GAIJI):
            if t.text in QUOTES:
                continue
            p.units.append(Unit(t.text, [], t.lb, t.code if t.kind == GAIJI else ""))
            p.token_index.append(k)
        elif t.kind == NOTE:
            _add_note(p, t.text, t.note_type or classify_note(t.text))
        elif t.kind == PUNCT and t.text in BREAK_PUNCT and p.units:
            p.puncts.add(len(p.units) - 1)
    return p


_NOTE_RE = re.compile(r"[(（]([^)）]*)[)）]")


def parse_text(text: str) -> _Parsed:
    """解析使用者輸入的咒文，例如「唵(引)麼抳鉢訥銘(二合)吽(引)」。「|」代表手動切點。"""
    p = _Parsed([], {}, set(), {})
    manual: set[int] = set()
    pos = 0
    for m in re.finditer(r"[(（][^)）]*[)）]|\||.", text):
        tok = m.group(0)
        if tok == "|":
            if p.units:
                manual.add(len(p.units) - 1)
        elif tok[0] in "(（":
            inner = tok[1:-1]
            _add_note(p, inner, classify_note(inner))
        elif tok in BREAK_PUNCT:
            if p.units:
                p.puncts.add(len(p.units) - 1)
        elif tok in QUOTES or tok.isspace():
            continue
        else:
            p.units.append(Unit(tok))
        pos = m.end()
    p.manual = manual  # type: ignore[attr-defined]
    return p


def raw_span(par: Paragraph, p: _Parsed, start: int, end: int) -> str:
    """段落中第 start～end 個字（含其後的夾注與標點）的原文，夾注以 (…) 表示。"""
    t0 = p.token_index[start]
    t1 = p.token_index[end + 1] if end + 1 < len(p.token_index) else len(par.tokens)
    out = []
    for t in par.tokens[t0:t1]:
        if t.kind in (CHAR, GAIJI) and t.text not in QUOTES:
            out.append(t.text)
        elif t.kind == NOTE:
            out.append(f"({t.text})")
        elif t.kind == PUNCT and t.text in BREAK_PUNCT:
            out.append(t.text)
    return "".join(out).rstrip("".join(BREAK_PUNCT))


def segments_from_raw(raw: str, units: list[Unit] | None = None, manual: str | None = None,
                      max_len: int = DEFAULT_MAX_LEN) -> list[Segment]:
    """由存起來的原文重新分句；units 用來補回行號與缺字代碼。"""
    segs = split(raw, max_len=max_len)
    if manual:
        segs = resplit(units_of(segs), manual)
    if units:
        flat = units_of(segs)
        if [u.char for u in flat] == [u.char for u in units]:
            for a, b in zip(flat, units):
                a.lb, a.gaiji = b.lb, b.gaiji
    return segs


def _cut(units: list[Unit], cuts: list[int]) -> list[list[Unit]]:
    out, start = [], 0
    for c in sorted(set(cuts)):
        if start <= c < len(units) - 1:
            out.append(units[start: c + 1])
            start = c + 1
    out.append(units[start:])
    return [x for x in out if x]


def _find_all(hanzi: str, words: list[str]) -> list[tuple[int, int]]:
    hits = []
    for w in words:
        for m in re.finditer(re.escape(w), hanzi):
            hits.append((m.start(), m.end()))
    return hits


def structure_cuts(units: list[Unit], max_len: int = DEFAULT_MAX_LEN) -> tuple[list[int], set[int]]:
    """回傳（切點, 由字數平均切出的切點）。切點 i 表示在第 i 個字之後切。"""
    hanzi = "".join(u.char for u in units)
    cuts: set[int] = set()
    for s, _ in _find_all(hanzi, HEAD_WORDS):
        if s > 0:
            cuts.add(s - 1)
    for s, e in _find_all(hanzi, TADYATHA):
        if s > 0:
            cuts.add(s - 1)
        cuts.add(e - 1)
    for _, e in _find_all(hanzi, TAIL_WORDS):
        cuts.add(e - 1)
    for s, e in _find_all(hanzi, SEED_WORDS):
        if s > 0:
            cuts.add(s - 1)
        cuts.add(e - 1)
    cuts = {c for c in cuts if 0 <= c < len(units) - 1}
    length_cuts: set[int] = set()
    bounds = [-1] + sorted(cuts) + [len(units) - 1]
    for a, b in zip(bounds, bounds[1:]):
        n = b - a
        if n > max_len:
            k = math.ceil(n / max_len)
            for j in range(1, k):
                length_cuts.add(a + round(n * j / k))
    return sorted(cuts | length_cuts), length_cuts


def _build(p: _Parsed, cuts: list[int], basis: str, labels: dict[int, str] | None = None,
           length_cuts: set[int] | None = None) -> list[Segment]:
    segs = []
    start = 0
    for i, chunk in enumerate(_cut(p.units, cuts), 1):
        end = start + len(chunk) - 1
        comments = [c for k in range(start, end + 1) for c in p.comments.get(k, [])]
        b = basis
        if length_cuts and (end in length_cuts or (start - 1) in length_cuts):
            b = "length"
        segs.append(Segment(i, chunk, (labels or {}).get(end, ""), b, comments))
        start = end + 1
    return segs


def split(source: Paragraph | str, *, max_len: int = DEFAULT_MAX_LEN, prefer: str = "auto") -> list[Segment]:
    """把一段咒文切成句子。prefer：auto（依優先順序）、number、punct、structure。"""
    p = parse_paragraph(source) if isinstance(source, Paragraph) else parse_text(source)
    if not p.units:
        return []
    manual = getattr(p, "manual", set())
    if manual:
        return _build(p, sorted(manual), "manual")
    if prefer in ("auto", "number") and p.numbers:
        return _build(p, sorted(p.numbers), "number", p.numbers)
    if prefer in ("auto", "punct") and p.puncts:
        return _build(p, sorted(p.puncts), "punct")
    cuts, length_cuts = structure_cuts(p.units, max_len)
    if not cuts:
        return _build(p, [], "whole")
    return _build(p, cuts, "structure", length_cuts=length_cuts)


def resplit(units: list[Unit], spec: str) -> list[Segment]:
    """依使用者給的「揭帝|揭帝|般羅揭帝」重新切句。字必須與原本一致（不含夾注）。"""
    parts = [s for s in spec.replace("｜", "|").split("|")]
    joined = "".join(parts).replace(" ", "")
    original = "".join(u.char for u in units)
    if joined != original:
        raise ValueError(f"切分後的字與原文不一致：\n原文：{original}\n輸入：{joined}")
    cuts, n = [], 0
    for part in parts[:-1]:
        n += len(part.replace(" ", ""))
        cuts.append(n - 1)
    p = _Parsed(units, {}, set(), {})
    return _build(p, cuts, "manual")


def units_of(segments: list[Segment]) -> list[Unit]:
    return [u for s in segments for u in s.units]
