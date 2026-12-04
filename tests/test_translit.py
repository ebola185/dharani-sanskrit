from app.translit import to_indic, to_zhuyin, transliterate


def test_devanagari():
    assert to_indic("namo ratnatrayāya") == "नमो रत्नत्रयाय"
    assert to_indic("oṃ svāhā") == "ओं स्वाहा"
    assert to_indic("nīlakaṇṭhāya") == "नीलकण्ठाय"


def test_siddham():
    s = to_indic("oṃ", "siddham")
    assert s == "\U0001158C\U000115BD"
    assert to_indic("svā", "siddham") == "\U000115AD\U000115BF\U000115AA\U000115AF"


def test_zhuyin():
    assert to_zhuyin("namo ratnatrayāya") == "ㄋㄚ ㄇㄛ　ㄖㄚㄉ ㄋㄚ ㄉㄖㄚ ㄧㄚー ㄧㄚ"
    assert to_zhuyin("oṃ") == "ㄛㄇ"
    assert to_zhuyin("svāhā") == "ㄙㄨㄚー ㄏㄚー"


def test_hyphen_marks_are_ignored():
    r = transliterate("nama āryā-")
    assert r["deva"] == "नम आर्या"
