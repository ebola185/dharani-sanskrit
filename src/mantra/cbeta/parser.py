"""解析 CBETA 經文：TEI P5 XML（GitHub）與 API 整卷 HTML 兩種格式。

兩種格式都轉成同一個 Juan 結構，保留：
- 夾注（<note place="inline"> / <small class="inline-note">）
- 缺字（<g ref="#CB…"> / <a class="gaijiAnchor">），保留原始代碼與組字式
- 行號（<lb n="…"> / <span class="lb">）
- 校勘註標與卷末校勘註；XML 另外保留結構化的各版本讀法（宋、元、明…）
"""

from __future__ import annotations

import re

from lxml import etree, html as lxml_html

from mantra.cbeta.models import (
    CHAR, FOREIGN, GAIJI, NOTE, NOTEREF, PUNCT, PUNCT_CHARS,
    Apparatus, Juan, Paragraph, Reading, Token, classify_note,
)

TEI = "http://www.tei-c.org/ns/1.0"
CB = "http://www.cbeta.org/ns/1.0"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"tei": TEI, "cb": CB}


def _local(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _qual(tag) -> str:
    """回傳 'cb:juan' 或 'p' 這種帶前綴的名稱。"""
    if not isinstance(tag, str):
        return ""
    if tag.startswith("{" + CB + "}"):
        return "cb:" + _local(tag)
    return _local(tag)


class _Builder:
    """依文件順序累積段落與記號。"""

    def __init__(self) -> None:
        self.paragraphs: list[Paragraph] = []
        self.current: Paragraph | None = None
        self.lb = ""
        self.app = ""  # 目前所在的校勘範圍
        self.active = True  # 是否在目標卷內

    def open(self, kind: str, xml_id: str = "") -> Paragraph | None:
        prev = self.current
        self.close()
        self.current = Paragraph(kind=kind, xml_id=xml_id)
        return prev

    def close(self) -> None:
        if self.current is not None and not self.current.is_empty():
            self.paragraphs.append(self.current)
        self.current = None

    def add(self, tok: Token) -> None:
        if not self.active:
            return
        if self.current is None:
            self.current = Paragraph(kind="text")
        tok.lb = tok.lb or self.lb
        if not tok.app and self.app and tok.kind in (CHAR, GAIJI, PUNCT):
            tok.app = self.app
        self.current.tokens.append(tok)

    def add_text(self, s: str | None) -> None:
        if not s:
            return
        for ch in s:
            if ch in "\n\r\t":
                continue
            self.add(Token(PUNCT if ch in PUNCT_CHARS else CHAR, ch))


# ---------------------------------------------------------------------------
# TEI P5 XML
# ---------------------------------------------------------------------------

_XML_BLOCKS = {
    "p": None,  # kind 依 cb:type 決定
    "head": "head",
    "byline": "byline",
    "l": "verse",
    "cb:jhead": "juan",
    "cb:docNumber": "head",
    "item": "text",
    "cb:dialog": "text",
}
_XML_SKIP = {"cb:mulu", "figure", "graphic", "pb", "rdg", "sic", "orig", "teiHeader", "back", "cb:sg"}


def _gaiji_table(root) -> dict[str, dict[str, str]]:
    table: dict[str, dict[str, str]] = {}
    for ch in root.iter(f"{{{TEI}}}char"):
        cid = ch.get(f"{{{XML_NS}}}id")
        info: dict[str, str] = {}
        for prop in ch.iter(f"{{{TEI}}}charProp"):
            name = prop.findtext(f"{{{TEI}}}localName")
            value = prop.findtext(f"{{{TEI}}}value")
            if name and value:
                info[name] = value
        for m in ch.iter(f"{{{TEI}}}mapping"):
            if m.get("type") in ("unicode", "normal_unicode") and m.text:
                info.setdefault(m.get("type"), m.text)
        table[cid] = info
    return table


def _unicode_from_mapping(s: str) -> str:
    m = re.match(r"U\+([0-9A-Fa-f]+)", s or "")
    return chr(int(m.group(1), 16)) if m else ""


def _is_pua(text: str) -> bool:
    return any(0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 for c in text)


def _witness_table(root) -> dict[str, str]:
    return {
        w.get(f"{{{XML_NS}}}id"): (w.text or "").strip()
        for w in root.iter(f"{{{TEI}}}witness")
    }


def _wits(attr: str | None, table: dict[str, str]) -> list[str]:
    return [table.get(w.lstrip("#"), w.lstrip("#")) for w in (attr or "").split()]


def _reading_text(el) -> str:
    """lem / rdg 的文字；<space> 視為空。不含 lem 裡附帶的 <note>。"""
    parts = []
    if el.text:
        parts.append(el.text)
    for child in el:
        if _local(child.tag) == "g":
            parts.append(child.text or "")
        if child.tail:
            parts.append(child.tail)
    return "".join(parts).strip()


def _clean_note(el) -> str:
    """夾注文字：去掉換行與空白（缺字取其顯示字）。"""
    return re.sub(r"\s+", "", "".join(el.itertext()))


def parse_xml_p5(data: bytes | str, juan: int | None = None) -> Juan:
    """解析 CBETA TEI P5 XML 檔。juan 為 None 時取整個檔案。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = etree.fromstring(data, parser=etree.XMLParser(huge_tree=True, remove_comments=True))
    file_id = root.get(f"{{{XML_NS}}}id") or ""  # T08n0251
    m = re.match(r"([A-Z]+)(\d+)n(\w+)", file_id)
    vol = f"{m.group(1)}{m.group(2)}" if m else ""
    work = f"{m.group(1)}{m.group(3)}" if m else ""
    edition = m.group(1) if m else "T"

    title = ""
    for t in root.iterfind(".//tei:titleStmt/tei:title", NS):
        if t.get("level") == "m":
            title = (t.text or "").strip()
    byline = (root.findtext(".//tei:titleStmt/tei:author", namespaces=NS) or "").strip()

    gaiji = _gaiji_table(root)
    witnesses = _witness_table(root)
    has_milestones = root.find(".//tei:milestone[@unit='juan']", NS) is not None

    b = _Builder()
    b.active = juan is None or not has_milestones
    anchors_app: dict[str, str] = {}  # beg 錨點 id → app id
    app_ends: dict[str, str] = {}  # end 錨點 id → app id

    # 先讀卷末校勘，才知道哪些錨點是校勘範圍的起訖
    apparatus: dict[str, Apparatus] = {}
    back = root.find(".//tei:back", NS)
    if back is not None:
        for i, app in enumerate(back.iter(f"{{{TEI}}}app")):
            frm = (app.get("from") or "").lstrip("#")
            to = (app.get("to") or "").lstrip("#")
            lem = app.find(f"{{{TEI}}}lem")
            if lem is None or not frm:
                continue
            aid = frm.removeprefix("beg")
            apparatus[aid] = Apparatus(
                id=aid,
                lem=Reading(_reading_text(lem), _wits(lem.get("wit"), witnesses)),
                readings=[
                    Reading(_reading_text(r), _wits(r.get("wit"), witnesses))
                    for r in app.iterfind(f"{{{TEI}}}rdg")
                ],
            )
            anchors_app[frm] = aid
            app_ends[to] = aid

    def walk(el) -> None:
        name = _qual(el.tag)
        if name in _XML_SKIP:
            return  # 不處理內容，但 tail 由呼叫端處理
        if name == "milestone" and el.get("unit") == "juan":
            if juan is not None:
                b.close()
                b.active = int(el.get("n", "0")) == juan
            return
        if name == "lb":
            if el.get("ed", edition) == edition:
                b.lb = el.get("n", b.lb)
            return
        if name == "anchor":
            aid = el.get(f"{{{XML_NS}}}id") or ""
            if aid.startswith(("nkr_note_orig_", "nkr_note_add_")):
                b.add(Token(NOTEREF, "", code=el.get("n", "")))
            elif aid in anchors_app:
                b.app = anchors_app[aid]
            elif aid in app_ends:
                b.app = ""
            return
        if name == "note":
            place = el.get("place", "")
            if "inline" in place or "interlinear" in place:
                text = _clean_note(el)
                b.add(Token(NOTE, text, note_type=classify_note(text)))
                # 夾注跨行時，後面的字要接續新的行號
                for lb in el.iter(f"{{{TEI}}}lb"):
                    if lb.get("ed", edition) == edition:
                        b.lb = lb.get("n", b.lb)
            return
        if name == "g":
            ref = (el.get("ref") or "").lstrip("#")
            info = gaiji.get(ref, {})
            text = el.text or ""
            if not text or _is_pua(text):
                # 私用區字元在一般電腦上無法顯示，改用 CBETA 的通用字或 Unicode 對應
                text = info.get("normalized form") or _unicode_from_mapping(info.get("unicode", "")) \
                    or _unicode_from_mapping(info.get("normal_unicode", "")) or info.get("composition", "") or text
            b.add(Token(GAIJI, text, code=ref, composition=info.get("composition", "")))
            return
        if name == "caesura":
            b.add(Token(PUNCT, "　"))
            return
        if name == "space":
            return
        if name == "cb:t":
            lang = el.get(f"{{{XML_NS}}}lang", "")
            if lang.startswith("zh"):
                b.add_text(el.text)
                for child in el:
                    walk(child)
                    b.add_text(child.tail)
            else:
                b.add(Token(FOREIGN, "".join(el.itertext()).strip(), lang=lang))
            return

        kind = _XML_BLOCKS.get(name, "") if name in _XML_BLOCKS else ""
        is_block = name in _XML_BLOCKS
        if is_block:
            if name == "p":
                kind = "dharani" if el.get(f"{{{CB}}}type") == "dharani" else "text"
            prev = b.current if name == "l" else None
            b.open(kind, el.get(f"{{{XML_NS}}}id", ""))
        b.add_text(el.text)
        for child in el:
            walk(child)
            b.add_text(child.tail)
        if is_block:
            b.close()
            del prev

    body = root.find(".//tei:body", NS)
    if body is not None:
        walk(body)
    b.close()

    # 只保留目標卷內實際出現的校勘條目
    used = {t.app for p in b.paragraphs for t in p.tokens if t.app}
    footnotes: dict[str, str] = {}
    if back is not None:
        refs = {t.code for p in b.paragraphs for t in p.tokens if t.kind == NOTEREF}
        for note in back.iter(f"{{{TEI}}}note"):
            n = note.get("n", "")
            ntype = note.get("type", "")
            if n in refs and ntype in ("orig", "mod", "add"):
                text = "".join(note.itertext()).strip()
                # 有 CBETA 修訂（mod）時以修訂版為主，原註附在後面
                if ntype in ("mod", "add"):
                    footnotes[n] = text + (f"｜大正原註：{footnotes[n]}" if n in footnotes else "")
                elif n in footnotes:
                    footnotes[n] += f"｜大正原註：{text}"
                else:
                    footnotes[n] = text

    return Juan(
        work=work,
        juan=juan or 1,
        vol=vol,
        title=title,
        byline=byline,
        source="xml-p5",
        paragraphs=b.paragraphs,
        footnotes=footnotes,
        apparatus={k: v for k, v in apparatus.items() if k in used},
    )


def list_juans_in_xml(data: bytes | str) -> list[int]:
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = etree.fromstring(data, parser=etree.XMLParser(huge_tree=True))
    ns = [int(m.get("n")) for m in root.iterfind(".//tei:milestone[@unit='juan']", NS)]
    return ns or [1]


# ---------------------------------------------------------------------------
# CBETA API /juans 回傳的 HTML
# ---------------------------------------------------------------------------

_LB_ID = re.compile(r"_p(\w+)$")


def _classes(el) -> set[str]:
    return set((el.get("class") or "").split())


def parse_juan_html(html_text: str, work: str, juan: int) -> Juan:
    doc = lxml_html.fromstring(html_text)
    title = (doc.findtext(".//title") or "").strip()
    b = _Builder()

    def walk(el) -> None:
        tag = el.tag if isinstance(el.tag, str) else ""
        cls = _classes(el)
        if not tag:
            return
        if "lb" in cls and tag == "span":
            m = _LB_ID.search(el.get("id", ""))
            if m:
                b.lb = m.group(1)
            return
        if cls & {"lineInfo", "facsimile"} or tag in ("img", "script", "style"):
            return
        if tag == "small" and "inline-note" in cls:
            text = _clean_note(el)
            b.add(Token(NOTE, text, note_type=classify_note(text)))
            for lb in el.iter("span"):
                m = _LB_ID.search(lb.get("id", "")) if "lb" in _classes(lb) else None
                if m:
                    b.lb = m.group(1)
            return
        if tag == "a" and "noteAnchor" in cls:
            if "star" not in cls:
                b.add(Token(NOTEREF, "", code=(el.get("href") or "").lstrip("#n")))
            return
        if tag == "a" and "gaijiAnchor" in cls:
            b.add(Token(GAIJI, el.text_content(), code=(el.get("href") or "").lstrip("#")))
            return
        if tag == "span" and "pc" in cls:
            for ch in el.text_content():
                b.add(Token(PUNCT, ch))
            return

        block = tag == "p" or (tag == "div" and cls & {"lg-row", "byline", "head"})
        if block:
            if "dharani" in cls:
                kind = "dharani"
            elif "juan" in cls:
                kind = "juan"
            elif "head" in cls or el.get("data-head-level"):
                kind = "head"
            elif "byline" in cls:
                kind = "byline"
            elif "lg-row" in cls:
                kind = "verse"
            else:
                kind = "text"
            b.open(kind)
        b.add_text(el.text)
        for child in el:
            walk(child)
            b.add_text(child.tail)
        if block:
            b.close()

    body = doc.get_element_by_id("body", None)
    if body is not None:
        walk(body)
    b.close()

    footnotes = {}
    back = doc.get_element_by_id("back", None)
    if back is not None:
        for div in back.iter("div"):
            if "footnote" in _classes(div):
                footnotes[div.get("id", "").lstrip("n")] = div.text_content().strip()

    return Juan(
        work=work,
        juan=juan,
        title=title,
        source="api",
        paragraphs=b.paragraphs,
        footnotes=footnotes,
    )
