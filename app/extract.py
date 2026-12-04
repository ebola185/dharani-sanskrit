"""從 CBETA 卷 HTML 抽出咒文。

CBETA 把咒文放在 <p class="dharani">，句號（一、二、三…）與音註（上聲、二合、引…）
放在 <small class="inline-note"> 裡。連續的 dharani 段落視為同一部咒。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

from bs4 import BeautifulSoup, NavigableString, Tag

NUMERAL = re.compile(r"^[一二三四五六七八九十百千]+$")
STRIP = re.compile(r"[\s　「」『』。，、：；！？（）()]")
GAIJI = {"[薩-產+(辛/工)]": "薩"}


@dataclass
class Segment:
    text: str
    number: str | None = None
    notes: list[dict] = field(default_factory=list)  # {"pos": 註前的字數, "text": 註文}


@dataclass
class Dharani:
    index: int
    context: str
    segments: list[Segment]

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
    return STRIP.sub("", text)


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


def _prev_paragraph(p: Tag) -> Tag | None:
    sib = p.find_previous_sibling()
    while sib is not None and sib.name != "p":
        sib = sib.find_previous_sibling()
    return sib


def extract_dharanis(html: str) -> tuple[str, list[Dharani]]:
    """回傳 (經名, 咒列表)。"""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for junk in soup.select("span.lb, span.lineInfo, a.noteAnchor, a.facsimile"):
        junk.decompose()

    groups: list[Dharani] = []
    prev_p: Tag | None = None
    for p in soup.select("p.dharani"):
        before = _prev_paragraph(p)
        if not groups or before is not prev_p:
            ctx = ""
            if before is not None and "dharani" not in (before.get("class") or []):
                ctx = before.get_text("", strip=True)[-60:]
            groups.append(Dharani(index=len(groups), context=ctx, segments=[]))
            cur = Segment(text="")
        g = groups[-1]
        for node in p.children:
            if isinstance(node, Tag) and node.name == "small":
                t = node.get_text("", strip=True)
                if NUMERAL.match(t):
                    cur.number = t
                    g.segments.append(cur)
                    cur = Segment(text="")
                else:
                    cur.notes.append({"pos": len(cur.text), "text": t})
            else:
                cur.text += normalize(node.get_text("") if isinstance(node, Tag) else str(node))
        prev_p = p
        # 段落結束時若還有未編號的文字，留到下一段（同一部咒跨段落）
        nxt = p.find_next_sibling()
        while nxt is not None and nxt.name != "p":
            nxt = nxt.find_next_sibling()
        if nxt is None or "dharani" not in (nxt.get("class") or []):
            if cur.text:
                g.segments.append(cur)
            cur = Segment(text="")
    return title, groups
