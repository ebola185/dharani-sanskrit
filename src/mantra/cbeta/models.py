"""CBETA 經文的結構化資料模型。

一卷經文 = 多個段落（Paragraph），每個段落是一串記號（Token）。
夾注、缺字、校勘註標都保留成獨立記號，不會被丟掉。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

# 記號種類
CHAR = "char"  # 正文字（含標點以外的一切正文）
PUNCT = "punct"  # 標點（CBETA 新式標點，非原典所有）
NOTE = "note"  # 夾注（小字註），例如 引、二合、一
GAIJI = "gaiji"  # 缺字（CBETA 組字），text 為可顯示的字
NOTEREF = "noteref"  # 校勘註標，指向卷末註 footnotes[n]
FOREIGN = "foreign"  # 非漢文（如悉曇、梵文轉寫）

# 夾注分類
NOTE_NUMBER = "number"  # 句數：一、二、十三…
NOTE_PHONETIC = "phonetic"  # 音譯註記：引、二合、半音、去、上…
NOTE_FANQIE = "fanqie"  # 反切注音：蘇紇反、多曷切
NOTE_COMMENT = "comment"  # 其他說明文字

_CJK_DIGITS = "〇一二三四五六七八九十百千"
_NUMBER_RE = re.compile(rf"^[{_CJK_DIGITS}]+句?$")
_PHONETIC_TERMS = (
    "二合", "三合", "四合", "引", "半音", "去", "上", "入", "平", "彈舌", "轉舌",
    "鼻音", "重", "輕", "長", "短", "聲", "合", "反", "切", "呼",
)
PUNCT_CHARS = set("，。、；：「」『』（）？！《》〈〉．·…—　 ")


def classify_note(text: str) -> str:
    """把夾注分成句數、音譯註記、其他說明三類。

    「二合引」「引一」這類混合註記若同時含句數與音註，歸為音譯註記，
    句數另外由 split_note_number() 取出。
    """
    t = text.strip()
    if _NUMBER_RE.match(t):
        return NOTE_NUMBER
    if re.match(r"^[^\s引合]{2}[反切]$", t):
        return NOTE_FANQIE
    if len(t) <= 6 and any(term in t for term in _PHONETIC_TERMS):
        return NOTE_PHONETIC
    return NOTE_COMMENT


def split_note_number(text: str) -> tuple[str, str]:
    """把「引一」「二合三」拆成（音註, 句數）。不含句數時句數為空字串。"""
    t = text.strip()
    m = re.match(rf"^(.*?(?:引|合|音|舌|去|上|入|聲))([{_CJK_DIGITS}]+)句?$", t)
    if m:
        return m.group(1), m.group(2)
    return t, ""


@dataclass
class Token:
    kind: str
    text: str
    lb: str = ""  # 行號，如 0848c21
    note_type: str = ""  # 夾注分類（kind == NOTE 時）
    code: str = ""  # 缺字代碼（CB00754）或校勘註號（0848005）
    composition: str = ""  # 缺字組字式
    app: str = ""  # 所屬校勘條目 id（卷末 apparatus）
    lang: str = ""  # FOREIGN 的語言

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v}


@dataclass
class Paragraph:
    kind: str  # dharani / text / verse / head / byline / juan
    tokens: list[Token] = field(default_factory=list)
    xml_id: str = ""

    @property
    def start_lb(self) -> str:
        for t in self.tokens:
            if t.lb:
                return t.lb
        return ""

    @property
    def end_lb(self) -> str:
        for t in reversed(self.tokens):
            if t.lb:
                return t.lb
        return ""

    def text(self, notes: bool = True, punct: bool = True, noterefs: bool = False) -> str:
        """組回字串。notes=True 時夾注以 (…) 表示，與 CBETA 網頁一致。"""
        out = []
        for t in self.tokens:
            if t.kind in (CHAR, GAIJI):
                out.append(t.text)
            elif t.kind == PUNCT and punct:
                out.append(t.text)
            elif t.kind == NOTE and notes:
                out.append(f"({t.text})")
            elif t.kind == NOTEREF and noterefs:
                out.append(f"[{t.code}]")
            elif t.kind == FOREIGN and notes:
                out.append(f"〈{t.text}〉")
        return "".join(out)

    def notes(self) -> list[Token]:
        return [t for t in self.tokens if t.kind == NOTE]

    def is_empty(self) -> bool:
        return not any(t.kind in (CHAR, GAIJI, NOTE, FOREIGN) for t in self.tokens)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "xml_id": self.xml_id,
            "start_lb": self.start_lb,
            "end_lb": self.end_lb,
            "text": self.text(),
            "tokens": [t.to_dict() for t in self.tokens],
        }


@dataclass
class Reading:
    text: str
    witnesses: list[str]  # 例：["【宋】", "【元】", "【明】"]


@dataclass
class Apparatus:
    """校勘條目：底本讀法（lem）與其他版本讀法（rdg）。只有 XML 來源有。"""

    id: str
    lem: Reading
    readings: list[Reading]


@dataclass
class Juan:
    work: str  # T0251
    juan: int
    vol: str = ""  # T08
    title: str = ""
    byline: str = ""
    dynasty: str = ""
    source: str = ""  # api / xml-p5
    source_url: str = ""
    paragraphs: list[Paragraph] = field(default_factory=list)
    footnotes: dict[str, str] = field(default_factory=dict)  # 註號 → 校勘註文字
    apparatus: dict[str, Apparatus] = field(default_factory=dict)

    @property
    def canon(self) -> str:
        return re.match(r"[A-Z]+", self.work).group(0) if self.work else ""

    @property
    def number(self) -> str:
        return self.work[len(self.canon):]

    def dharanis(self) -> list[Paragraph]:
        return [p for p in self.paragraphs if p.kind == "dharani"]

    def citation(self, lb: str = "", lb_end: str = "") -> str:
        """出處，如「CBETA T08, no. 251, p. 848c21-22」。"""
        num = self.number.lstrip("0") or self.number
        s = f"CBETA {self.vol or self.canon}, no. {num}"
        if lb:
            page = lb[:4].lstrip("0") or "0"
            s += f", p. {page}{lb[4]}{lb[5:].lstrip('0') or '0'}"
            if lb_end and lb_end != lb:
                if lb_end[:5] == lb[:5]:
                    s += f"-{lb_end[5:].lstrip('0')}"
                else:
                    s += f"-{lb_end[:4].lstrip('0')}{lb_end[4]}{lb_end[5:].lstrip('0')}"
        return s

    def to_dict(self) -> dict[str, Any]:
        return {
            "work": self.work,
            "juan": self.juan,
            "vol": self.vol,
            "title": self.title,
            "byline": self.byline,
            "dynasty": self.dynasty,
            "source": self.source,
            "source_url": self.source_url,
            "paragraphs": [p.to_dict() for p in self.paragraphs],
            "footnotes": self.footnotes,
            "apparatus": {
                k: {"lem": asdict(a.lem), "readings": [asdict(r) for r in a.readings]}
                for k, a in self.apparatus.items()
            },
        }


@dataclass
class SearchHit:
    work: str
    juan: int
    title: str
    byline: str = ""
    dynasty: str = ""
    vol: str = ""
    term_hits: int = 0
    contexts: list[tuple[str, str]] = field(default_factory=list)  # (行號, 上下文)
