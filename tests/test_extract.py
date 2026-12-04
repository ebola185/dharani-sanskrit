from pathlib import Path

from app.extract import chinese_numeral, extract_dharanis

HTML = (Path(__file__).parent / "fixtures" / "T1060_excerpt.html").read_text("utf-8")


def test_extracts_title_and_groups():
    title, groups = extract_dharanis(HTML)
    assert title.startswith("千手千眼觀世音菩薩")
    assert len(groups) == 2  # 大悲咒、日光菩薩咒（後者跨兩個段落）
    assert "大陀羅尼神妙章句" in groups[0].context
    assert len(groups[1].segments) == 3


def test_segments_numbers_and_notes():
    _, groups = extract_dharanis(HTML)
    segs = groups[0].segments
    assert [s.text for s in segs[:3]] == ["南無喝囉怛那哆囉夜㖿", "南無阿唎㖿", "婆盧羯帝爍鉢囉㖿"]
    om = segs[3]
    assert om.text == "唵" and om.number == "四"
    assert om.notes == [{"pos": 1, "text": "上聲"}]
    # 跨行的序號「十／九」、夾在序號裡的校勘註
    assert segs[4].number == "十九"
    assert segs[5].number == "七十九"
    # 句中的校勘註與 cbeta 標記不影響文字
    assert segs[6].text == "唵悉殿都曼哆囉鉢馱耶"
    assert segs[-1].text == "娑婆訶"


def test_chinese_numeral():
    assert chinese_numeral("八十二") == 82
    assert chinese_numeral("十九") == 19
    assert chinese_numeral("七") == 7
