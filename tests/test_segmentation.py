from pathlib import Path

from app.extract import extract_dharanis, heuristic_split, segment_text

FIX = Path(__file__).parent / "fixtures"


def texts(name):
    _, groups = extract_dharanis((FIX / f"{name}_excerpt.html").read_text("utf-8"))
    return groups, [s.text for s in groups[0].segments]


def test_heart_sutra_split_on_fullwidth_spaces():
    _, t = texts("T0251")
    assert t == ["揭帝", "揭帝", "般羅揭帝", "般羅僧揭帝", "菩提", "莎婆訶"]


def test_punctuation_marks_split_phrases():
    groups, t = texts("ZW0098")
    assert t[:3] == ["那謨喝囉怛那", "多囉夜耶", "那謨阿唎耶"]
    assert t[-1] == "薩婆訶" and groups[0].segments[-1].gloss == "止"


def test_numbered_with_ju_suffix_and_pron_notes():
    groups, t = texts("T0257")
    seg = groups[0].segments[0]
    assert seg.number == "一句" and [n["text"] for n in seg.notes] == ["切身", "引"]
    assert t[1:] == ["唵", "誐帝", "誐帝"]


def test_explanatory_glosses_split_and_long_phrases_get_heuristic_cuts():
    groups, t = texts("T1111")
    assert t[0] == "曩謨羅怛曩怛羅夜也" and groups[0].segments[0].gloss == "三寶"
    assert "冒地薩怛嚩也" in t
    assert groups[0].split_method == "heuristic"
    # 「去、引」是音註，不是句界
    assert "阿" not in t


def test_heuristic_split_rules():
    assert heuristic_split("曩莫阿哩也嚩路枳帝濕嚩囉野娑嚩賀唵阿嚕力迦娑嚩賀") == [
        "曩莫阿哩也", "嚩路枳帝濕嚩囉野娑嚩賀", "唵阿嚕力迦娑嚩賀"]


def test_segment_pasted_text():
    segs = segment_text("南無喝囉怛那哆囉夜耶(一) 南無阿唎耶(二)，婆盧羯帝爍缽囉耶（三）")
    assert [s.text for s in segs] == ["南無喝囉怛那哆囉夜耶", "南無阿唎耶", "婆盧羯帝爍缽囉耶"]
