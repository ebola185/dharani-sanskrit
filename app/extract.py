"""從 CBETA 卷 HTML 抽出咒文並分段。

CBETA 把咒文放在 <p class="dharani">。各版本標記句讀的方式不同，以下都視為句界：
- 夾註句號（<small class="inline-note"> 內的「一、二、三…」）
- 標點與全形空格（「。」「，」「　」）
- 較長的解說夾註（如「此是觀世音菩薩本身」）
音註（上聲、二合、引、X反…）不是句界，連同位置一起保留。
完全沒有句界的長咒，再用「娑婆訶之後、南無／唵之前」等規則補切。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from bs4 import BeautifulSoup, NavigableString, Tag

NUMERAL = re.compile(r"^[一二三四五六七八九十百千]+句?$")
PRON_NOTE = re.compile(r"^(二合|三合|四合|引|引引|長引|切身|上|去|入|平|上聲|去聲|入聲|平聲|重|輕|短|長|鼻聲|鼻音|同上|同前|同聲|轉舌|轉舌呼之|彈舌|彈舌呼之|.{1,3}反|.{1,2}音|引聲)$")
BOUNDARY = set("。，、；：！？　 \n\t.,;|｜")
DROP = set("「」『』（）()〔〕【】《》〈〉")
GAIJI = {"[薩-產+(辛/工)]": "薩"}
INLINE_NUM = re.compile(r"[（(][一二三四五六七八九十百]+[)）]")

LONG = 12
DATIVE = re.compile(r"[野耶夜也㖿]")
SPLIT_AFTER = ["娑婆訶", "莎婆訶", "娑嚩賀", "薩嚩賀", "莎訶", "娑訶", "泮吒", "發吒"]
SPLIT_BEFORE = ["南無", "曩謨", "曩莫", "那謨", "娜謨", "怛姪他", "怛你也他", "怛儞也他", "唵"]


@dataclass
class Segment:
    text: str
    number: str | None = None
    notes: list[dict] = field(default_factory=list)  # 音註 {"pos": 註前字數, "text": 註文}
    gloss: str = ""  # 解說夾註


@dataclass
class Dharani:
    index: int
    context: str
    segments: list[Segment]
    split_method: str = "marked"  # marked：依原文句界；heuristic：規則補切

    @property
    def text(self) -> str:
        return "".join(s.text for s in self.segments)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["text"] = self.text
        return d


def normalize(text: str) -> str:
    for k, v in GAIJI.items():
        text = text.replace(k, v)
    return text


def chinese_numeral(s: str) -> int:
    digits = dict(zip("一二三四五六七八九", range(1, 10)))
    total, cur = 0, 0
    for ch in s:
        if ch in digits:
            cur = digits[ch]
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        elif ch == "百":
            total += (cur or 1) * 100
            cur = 0
    return total + cur


class _Builder:
    def __init__(self):
        self.segments: list[Segment] = []
        self.cur = Segment(text="")

    def close(self, number: str | None = None):
        if self.cur.text:
            if number:
                self.cur.number = number
            self.segments.append(self.cur)
            self.cur = Segment(text="")
        elif number and self.segments and not self.segments[-1].number:
            self.segments[-1].number = number

    def add_text(self, text: str):
        for ch in normalize(text):
            if ch in BOUNDARY:
                self.close()
            elif ch not in DROP:
                self.cur.text += ch

    def add_note(self, note: str):
        note = note.strip()
        if not note:
            return
        if NUMERAL.match(note):
            self.close(note)
        elif all(PRON_NOTE.match(x) for x in re.split(r"[、，]", note) if x) or note == "某甲":
            self.cur.notes.append({"pos": len(self.cur.text), "text": note})
        elif not self.cur.text and self.segments:
            self.segments[-1].gloss += note
        else:
            self.cur.gloss += note
            self.close()


def heuristic_split(text: str) -> list[str]:
    """沒有任何句界時的補切：娑婆訶等之後切、南無／唵等之前切。"""
    cuts = set()
    for w in SPLIT_AFTER:
        for m in re.finditer(re.escape(w), text):
            cuts.add(m.end())
    for w in SPLIT_BEFORE:
        for m in re.finditer(re.escape(w), text):
            cuts.add(m.start())
    # 南無 之後緊接的「喝囉怛那」等不要切；同一位置重複的切點自然合併
    pts = sorted(c for c in cuts if 0 < c < len(text))
    out, prev = [], 0
    for c in pts:
        if c - prev >= 2:
            out.append(text[prev:c])
            prev = c
    out.append(text[prev:])
    # 仍然太長的片段：在與格語尾（-āya：野／耶／夜／也／㖿）之後再切
    final = []
    for piece in out:
        while len(piece) > LONG:
            m = next((m for m in DATIVE.finditer(piece) if 3 <= m.end() <= len(piece) - 2), None)
            if not m:
                break
            final.append(piece[:m.end()])
            piece = piece[m.end():]
        final.append(piece)
    return [s for s in final if s]


def _maybe_heuristic(d: Dharani) -> Dharani:
    if any(len(s.text) > LONG for s in d.segments):
        segs: list[Segment] = []
        for s in d.segments:
            if len(s.text) > LONG:
                pos = 0
                for piece in heuristic_split(s.text):
                    notes = [{"pos": n["pos"] - pos, "text": n["text"]} for n in s.notes
                             if pos < n["pos"] <= pos + len(piece)]
                    segs.append(Segment(text=piece, notes=notes))
                    pos += len(piece)
                segs[-1].number, segs[-1].gloss = s.number, s.gloss
            else:
                segs.append(s)
        d.segments = segs
        d.split_method = "heuristic"
    return d


def segment_text(text: str) -> list[Segment]:
    """把使用者貼上的咒文分段：先依標點、空格與（一）（二）等序號，沒有的話用規則補切。"""
    text = INLINE_NUM.sub("|", text)
    b = _Builder()
    b.add_text(text)
    b.close()
    d = _maybe_heuristic(Dharani(index=0, context="", segments=b.segments))
    return d.segments


def _prev_paragraph(p: Tag) -> Tag | None:
    sib = p.find_previous_sibling()
    while sib is not None and sib.name != "p":
        sib = sib.find_previous_sibling()
    return sib


def _walk(node: Tag, b: _Builder):
    for child in node.children:
        if isinstance(child, NavigableString):
            b.add_text(str(child))
        elif isinstance(child, Tag):
            if child.name == "small" or "inline-note" in (child.get("class") or []):
                b.add_note(child.get_text("", strip=True))
            else:
                _walk(child, b)


def extract_dharanis(html: str) -> tuple[str, list[Dharani]]:
    """回傳 (經名, 咒列表)。"""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for junk in soup.select("span.lb, span.lineInfo, a.noteAnchor, a.facsimile, span.line_space"):
        junk.decompose()

    groups: list[Dharani] = []
    builders: list[_Builder] = []
    prev_p: Tag | None = None
    for p in soup.select("p.dharani"):
        before = _prev_paragraph(p)
        if not groups or before is not prev_p:
            ctx = ""
            if before is not None and "dharani" not in (before.get("class") or []):
                ctx = before.get_text("", strip=True)[-60:]
            groups.append(Dharani(index=len(groups), context=ctx, segments=[]))
            builders.append(_Builder())
        _walk(p, builders[-1])
        prev_p = p
    for g, b in zip(groups, builders):
        b.close()
        g.segments = b.segments
        _maybe_heuristic(g)
    groups = [g for g in groups if g.segments]
    for i, g in enumerate(groups):
        g.index = i
    return title, groups
