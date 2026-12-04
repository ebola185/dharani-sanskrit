"""Phase 3：音類、分句、對齊、版本搜尋、資料庫。"""

from pathlib import Path

import pytest

from fakes import FakeClient
from mantra.cbeta.parser import parse_xml_p5
from mantra.db import DB
from mantra.segment.aligner import DELETE, INSERT, SAME, SOUND, SUBST, build_table, locate, pair_similarity
from mantra.segment.splitter import resplit, segments_from_raw, split, units_of
from mantra.variants.finder import VariantFinder, feature_ngrams, resolve_seed
from mantra.variants.normalize import default_phonology

FIX = Path(__file__).parent / "fixtures"
HEART = ["0250", "0251", "0252", "0253", "0254", "0255", "0257"]


def dharani(name, juan=1, i=0):
    return parse_xml_p5((FIX / name).read_bytes(), juan).dharanis()[i]


@pytest.fixture(scope="module")
def ph():
    return default_phonology()


# -- 音類 ------------------------------------------------------------------

@pytest.mark.parametrize("a,b", [("莎", "娑"), ("訶", "賀"), ("帝", "諦"), ("婆", "嚩"), ("揭", "竭")])
def test_same_sound_variants(ph, a, b):
    assert ph.similarity(a, b) >= 0.85


@pytest.mark.parametrize("a,b", [("揭", "菩"), ("訶", "帝"), ("南", "揭")])
def test_different_sounds(ph, a, b):
    assert ph.similarity(a, b) < 0.6


def test_codes(ph):
    assert ph.code("莎") == "Sa" and ph.code("薩") == "Sat" and ph.code("訶") == "Ha"
    assert ph.code("僧") == "Seng"


def test_transcription_chars_via_phonetic_component(ph):
    r = ph.readings("嚩")[0]
    assert r.via == "縛"
    assert ph.readings("唎")[0].via == "利"
    assert ph.readings("㖿")[0].via == "耶"
    assert ph.readings("毘")[0].via == "毗"  # 人工異體表


def test_qieshen_char(ph):
    r = ph.readings("𭔞")[0]  # 寧也切身
    assert r.initial == "泥" and r.rhyme == "麻"


def test_unknown_char_only_matches_itself(ph):
    assert ph.code("𠧒").startswith("?")
    assert ph.similarity("𠧒", "𠧒") == 1.0
    assert ph.similarity("𠧒", "帝") == 0.0


# -- 分句 ------------------------------------------------------------------

def test_split_by_punctuation():
    segs = split(dharani("T08n0251.xml"))
    assert [s.hanzi for s in segs] == ["揭帝", "揭帝", "般羅揭帝", "般羅僧揭帝", "菩提", "莎婆訶"]
    assert segs[0].basis == "punct"


def test_split_by_number_notes():
    segs = split(dharani("T12n0368.xml"))
    assert len(segs) == 15 and segs[0].basis == "number"
    assert segs[0].label == "一" and segs[-1].label == "十五"
    assert segs[-1].hanzi == "莎婆訶"
    # 反切夾注附在字上
    assert segs[0].units[-1].char == "哆" and segs[0].units[-1].notes == ["多曷切"]


def test_number_combined_with_phonetic_note():
    segs = split(dharani("T20n1050.xml", 4, 2))
    assert segs[-1].label == "七"
    assert segs[-1].units[-1].notes == ["引"]  # 「引七」拆成音註「引」＋句數「七」


def test_number_with_ju_suffix():
    segs = split(dharani("T08n0257.xml"))
    assert segs[0].label == "一" and segs[0].hanzi == "怛𭔞他"


def test_commentary_notes_go_to_comments():
    segs = split(dharani("T20n1064.xml"))
    assert segs[0].comments and "觀世音菩薩本身" in segs[0].comments[0]
    assert all(n in ("上聲",) or len(n) <= 4 for s in segs for n in s.notes)


def test_split_by_structure_words():
    assert [s.hanzi for s in split("唵嘛呢叭咪吽")] == ["唵", "嘛呢叭咪", "吽"]
    segs = split("南無阿彌多婆夜哆他伽多夜哆地夜他阿彌利都婆毘")
    assert segs[0].basis in ("structure", "length")
    assert "哆地夜他" in [s.hanzi for s in segs]


def test_long_segments_balanced_by_length():
    segs = split("阿彌利都婆毘阿彌利哆悉耽婆毘阿彌唎哆", max_len=8)
    assert all(len(s.units) <= 8 for s in segs)
    assert any(s.basis == "length" for s in segs)


def test_text_input_with_notes():
    segs = split("唵(引)麼抳鉢訥銘(二合)吽(引)")
    assert [s.text for s in segs] == ["唵(引)", "麼抳鉢訥銘(二合)", "吽(引)"]


def test_manual_split():
    segs = split("揭帝|揭帝|般羅揭帝")
    assert segs[0].basis == "manual" and [s.hanzi for s in segs] == ["揭帝", "揭帝", "般羅揭帝"]
    re = resplit(units_of(split(dharani("T08n0251.xml"))), "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提莎婆訶")
    assert [s.hanzi for s in re] == ["揭帝揭帝", "般羅揭帝", "般羅僧揭帝", "菩提莎婆訶"]
    with pytest.raises(ValueError):
        resplit(units_of(re), "揭帝|揭諦")


# -- 對齊 ------------------------------------------------------------------

def test_pair_similarity_and_locate(ph):
    assert pair_similarity(list("揭帝揭帝"), list("揭諦揭諦"), ph) == 1.0
    sim, s, e = locate(list("麼抳鉢訥銘"), list("如是我聞唵麼抳鉢訥銘吽時"), ph)
    assert (sim, s, e) == (1.0, 5, 9)


def test_heart_sutra_alignment():
    names = [f"T{w}" for w in HEART]
    versions = [split(dharani(f"T08n{w}.xml")) for w in HEART]
    t = build_table(names, versions)
    assert t.names[t.reference] == "T0257"  # 有原文句數夾注的版本當參考
    by_row = {r.index: {n: c for n, c in zip(names, r.cells)} for r in t.rows}
    # 第 3 句（播囉誐帝）各版本都對上
    assert by_row[3]["T0251"].hanzi == "般羅揭帝"
    assert by_row[3]["T0255"].hanzi == "波囉峩帝"
    assert by_row[4]["T0254"].hanzi == "播囉散誐帝"
    # 差異分類
    row5 = by_row[5]
    assert row5["T0250"].hanzi == "菩提僧莎呵"
    assert INSERT in row5["T0250"].diffs  # 僧
    assert SOUND in row5["T0251"].diffs  # 冐→菩 或 莎婆 對 莎
    assert by_row[1]["T0251"].diffs and set(by_row[1]["T0251"].diffs) == {DELETE}  # 怛𭔞他 只有 T0257 有


def test_great_compassion_alignment():
    v1 = split(dharani("T20n1060.xml"))
    v2 = split(dharani("T20n1064.xml"))
    t = build_table(["T1060", "T1064"], [v1, v2])
    assert len(t.rows) == 84
    r4 = t.rows[3]
    assert r4.cells[0].hanzi == "菩提薩跢婆㖿" and r4.cells[1].hanzi == "菩提薩埵婆㖿"
    # 「唵」在 T1060 是第八十一句開頭，不應被併到前一句
    assert t.rows[79].cells[0].hanzi == "娑婆訶"
    assert t.rows[80].cells[0].hanzi.startswith("唵")
    assert not any(c.flags for r in t.rows for c in r.cells)


# -- 版本搜尋 ----------------------------------------------------------------

def test_feature_ngrams_avoid_common_chars():
    grams = feature_ngrams("揭帝揭帝般羅揭帝般羅僧揭帝菩提莎婆訶")
    assert grams and all(sum(ch in "莎婆訶菩提" for ch in g) <= 1 for g in grams)


def test_seed_from_alias_has_apparatus_alternates():
    seed = resolve_seed("心經咒", FakeClient())
    assert seed.hanzi == "揭帝揭帝般羅揭帝般羅僧揭帝菩提莎婆訶"
    assert "揭帝揭諦波羅揭諦波羅僧揭諦菩提薩婆訶" in seed.alternates  # 宋元明本
    assert seed.work_titles


def test_seed_from_location_and_text():
    seed = resolve_seed("T1050:4:0062c24", FakeClient())
    assert seed.raw == "唵(引)麼抳鉢訥銘(二合引)吽(引)"
    seed = resolve_seed("唵(引)麼抳鉢訥銘(二合)吽(引)", FakeClient())
    assert seed.hanzi == "唵麼抳鉢訥銘吽" and seed.source == "使用者輸入"


def test_find_heart_sutra_versions():
    """驗收案例 1：應能找到 T0250、T0252、T0253、T0254、T0255、T0257。"""
    client = FakeClient(titles={
        "般若波羅蜜多心經": ["T0251", "T0252", "T0253", "T0254", "T0255"],
        "摩訶般若波羅蜜大明呪經": ["T0250"],
        "佛說聖佛母般若波羅蜜多經": ["T0257"],
    })
    seed = resolve_seed("心經咒", client)
    cands = VariantFinder(client).find(seed)
    works = [c.work for c in cands]
    assert works[0] == "T0251" and cands[0].is_seed
    assert set(works) >= {"T0250", "T0252", "T0253", "T0254", "T0255", "T0257"}
    t0252 = next(c for c in cands if c.work == "T0252")
    assert t0252.score > 0.9 and t0252.citation == "CBETA T08, no. 252, p. 849b14-15"


def test_find_great_compassion_versions():
    """驗收案例 4：別名展開後找出 T1060、T1064。"""
    seed = resolve_seed("大悲咒", FakeClient())
    cands = VariantFinder(FakeClient()).find(seed)
    assert {"T1060", "T1064"} <= {c.work for c in cands}


def test_six_syllable_ignores_prose():
    seed = resolve_seed("六字大明咒", FakeClient())
    cands = VariantFinder(FakeClient()).find(seed)
    assert {c.lb_start for c in cands} == {"0062c24", "0061b14"}


# -- 資料庫 ------------------------------------------------------------------

def test_db_roundtrip_and_manual_split(tmp_path):
    db = DB(tmp_path / "m.db")
    mid = db.add_mantra("般若波羅蜜多咒", ["心經咒"])
    seed = resolve_seed("心經咒", FakeClient())
    vid = db.add_version(mid, work="T0251", juan=1, lb_start="0848c21", lb_end="0848c22",
                         citation="CBETA T08, no. 251, p. 848c21-22", units=seed.units, score=1.0, found_by="種子")
    db.conn.execute("UPDATE versions SET text=? WHERE id=?", (seed.raw, vid))
    v = db.version(vid)
    segs = segments_from_raw(v["text"], db.units(v))
    assert [s.hanzi for s in segs][:2] == ["揭帝", "揭帝"]
    assert segs[0].units[0].lb == "0848c21"
    db.set_manual_splits(vid, "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提|莎婆訶")
    v = db.version(vid)
    segs = segments_from_raw(v["text"], db.units(v), v["manual_splits"])
    assert [s.hanzi for s in segs][0] == "揭帝揭帝"
    db.replace_segments(vid, segs)
    assert len(db.segments(vid)) == 5
    edit = db.edits()[-1]
    assert edit["field"] == "manual_splits" and edit["old_value"] is None
