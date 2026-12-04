"""Phase 1：經文解析（夾注、缺字、行號、校勘）。"""

from pathlib import Path

import pytest

from mantra.cbeta.models import GAIJI, NOTE, NOTE_COMMENT, NOTE_NUMBER, NOTE_PHONETIC, classify_note, split_note_number
from mantra.cbeta.parser import list_juans_in_xml, parse_juan_html, parse_xml_p5

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def heart():
    return parse_xml_p5((FIX / "T08n0251.xml").read_bytes(), 1)


def test_heart_sutra_metadata(heart):
    assert heart.work == "T0251"
    assert heart.vol == "T08"
    assert heart.title == "般若波羅蜜多心經"
    assert heart.byline == "唐 玄奘譯"


def test_heart_sutra_dharani(heart):
    (p,) = heart.dharanis()
    assert p.text() == "「揭帝　揭帝　般羅揭帝　般羅僧揭帝　菩提　莎婆訶」"
    assert p.start_lb == "0848c21" and p.end_lb == "0848c22"
    assert heart.citation(p.start_lb, p.end_lb) == "CBETA T08, no. 251, p. 848c21-22"


def test_heart_sutra_apparatus_keeps_variant_readings(heart):
    app = heart.apparatus["0848007"]
    assert app.lem.text == "莎婆"
    readings = {r.text: r.witnesses for r in app.readings}
    assert readings["僧莎"] == ["【大】"]  # 大正藏原本作「菩提僧莎訶」
    assert readings["薩婆"] == ["【宋】", "【元】", "【明】"]
    # 正文中被校勘的字有標記
    p = heart.dharanis()[0]
    assert [t.text for t in p.tokens if t.app == "0848007"] == ["莎", "婆"]


def test_heart_sutra_taisho_footnote_with_sanskrit(heart):
    assert "pārasaṃgate" in heart.footnotes["0848004"]


def test_inline_notes_preserved():
    d = (FIX / "T20n1050.xml").read_bytes()
    assert list_juans_in_xml(d) == [1, 2, 3, 4]
    j = parse_xml_p5(d, 4)
    texts = [p.text() for p in j.dharanis()]
    assert "「唵(引)麼抳鉢訥銘(二合引)吽(引)」" in texts
    p = next(p for p in j.dharanis() if "曩莫" in p.text())
    notes = [(t.text, t.note_type) for t in p.notes()]
    assert ("入", NOTE_PHONETIC) in notes
    assert ("二", NOTE_NUMBER) in notes
    assert ("引七", NOTE_PHONETIC) in notes


def test_juan_selection_only_returns_that_juan():
    d = (FIX / "T20n1050.xml").read_bytes()
    j1 = parse_xml_p5(d, 1)
    assert any("卷第一" in p.text() for p in j1.paragraphs[:3])
    assert all("卷第四" not in p.text() for p in j1.paragraphs)


def test_gaiji_keeps_code_and_composition():
    j = parse_xml_p5((FIX / "T20n1064.xml").read_bytes(), 1)
    p = j.dharanis()[0]
    g = next(t for t in p.tokens if t.kind == GAIJI)
    assert (g.text, g.code, g.composition) == ("㖿", "CB01223", "[口*耶]")


def test_multiline_note_is_joined_and_line_numbers_advance():
    j = parse_xml_p5((FIX / "T20n1064.xml").read_bytes(), 1)
    notes = j.dharanis()[0].notes()
    assert notes[0].text == "此是觀世音菩薩本身，大須慈悲用心讀誦，勿高聲神性急"
    assert notes[0].note_type == NOTE_COMMENT
    assert (notes[1].text, notes[1].lb) == ("一", "0116b14")


@pytest.mark.parametrize(
    "text,kind",
    [("引", NOTE_PHONETIC), ("二合", NOTE_PHONETIC), ("二合引", NOTE_PHONETIC), ("半音", NOTE_PHONETIC),
     ("一", NOTE_NUMBER), ("二十三", NOTE_NUMBER), ("此是如意輪菩薩本身", NOTE_COMMENT)],
)
def test_classify_note(text, kind):
    assert classify_note(text) == kind


def test_split_note_number():
    assert split_note_number("引七") == ("引", "七")
    assert split_note_number("二合三") == ("二合", "三")
    assert split_note_number("二合") == ("二合", "")


def test_api_html_heart_sutra():
    j = parse_juan_html((FIX / "api_T0251_j1_excerpt.html").read_text(encoding="utf-8"), "T0251", 1)
    (p,) = j.dharanis()
    assert p.text() == "「揭帝　揭帝　般羅揭帝　般羅僧揭帝　菩提　莎婆訶」"
    assert p.start_lb == "0848c21" and p.end_lb == "0848c22"
    # 星號（同一校勘重複出現）不重複記錄註標
    assert [t.code for t in p.tokens if t.kind == "noteref"] == ["0848004", "0848005", "0848006", "0848007"]
    assert "僧莎【大】" in j.footnotes["0848007"]


def test_api_html_inline_notes_and_gaiji():
    j = parse_juan_html((FIX / "api_T1050_j4_excerpt.html").read_text(encoding="utf-8"), "T1050", 4)
    (p,) = j.dharanis()
    assert p.text() == "「唵(引)麼抳鉢訥銘(二合引)吽(引)」"
    assert [t.text for t in p.tokens if t.kind == NOTE] == ["引", "二合引", "引"]
    g = next(t for t in j.paragraphs[0].tokens if t.kind == GAIJI)
    assert (g.text, g.code) == ("櫱", "CB00754")


def test_api_and_xml_agree_on_heart_sutra(heart):
    api = parse_juan_html((FIX / "api_T0251_j1_excerpt.html").read_text(encoding="utf-8"), "T0251", 1)
    assert api.dharanis()[0].text() == heart.dharanis()[0].text()
