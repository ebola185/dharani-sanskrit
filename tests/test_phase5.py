"""Phase 5：漢字音譯 → 梵語 IAST 候選。"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from mantra.db import DB
from mantra.morphology.analyzer import Analyzer
from mantra.morphology.lexicon import Lexicon, build_lexicon
from mantra.reconstruct import llm
from mantra.reconstruct.candidates import Candidate, Reconstructor
from mantra.reconstruct.phonetic import PhoneticModel
from mantra.reconstruct.pipeline import reconstruct_units
from mantra.reconstruct.reference import ReferenceMatcher, learned_syllables, load_references
from mantra.sandhi.splitter import SandhiSplitter
from mantra.segment.splitter import parse_text

FIX = Path(__file__).parent / "fixtures" / "mw_subset.txt"


@pytest.fixture(scope="module")
def splitter(tmp_path_factory):
    db = tmp_path_factory.mktemp("lex") / "mw.sqlite"
    build_lexicon(FIX, db)
    return SandhiSplitter(Analyzer(Lexicon(db)))


@pytest.fixture(scope="module")
def rules(splitter):
    """純規則法（不用已知對照的逐字對應）。"""
    return Reconstructor(splitter, model=PhoneticModel())


def _opts(model, text):
    return [[s.text for s in g.options] for g in model.options(parse_text(text).units)]


# --- 音節候選 -----------------------------------------------------------------

def test_ziji_table():
    m = PhoneticModel()
    assert m.ziji["伽"][0][0] == "gha"
    opts = m.options(parse_text("伽").units)[0].options
    assert opts[0].text == "gha" and "悉曇字記" in opts[0].basis


def test_mc_rules_have_basis():
    m = PhoneticModel()
    g = m.options(parse_text("帝").units)[0]
    assert g.options[0].text == "te"
    assert "《廣韻》" in g.options[0].basis and "端母" in g.options[0].basis


def test_note_yin_lengthens():
    m = PhoneticModel()
    plain = _opts(m, "訶")[0]
    long_ = _opts(m, "訶(引)")[0]
    assert plain[0] == "ha" and long_[0] == "hā"


def test_note_erhe_cluster():
    m = PhoneticModel()
    groups = m.options(parse_text("薩嚩(二合)").units)
    assert len(groups) == 1 and groups[0].hanzi == "薩嚩"
    assert groups[0].options[0].text == "sva"
    assert "二合" in groups[0].options[0].basis


def test_note_zhong_aspirates():
    m = PhoneticModel()
    assert _opts(m, "陀(重)")[0][0] == "dha"


def test_fanqie_note():
    m = PhoneticModel()
    g = m.options(parse_text("哆(多曷切)").units)[0]
    assert any("反切" in s.basis for s in g.options)
    assert any(s.text == "tat" for s in g.options)


# --- 候選與字典打分 -------------------------------------------------------------

def test_heart_sutra_rules_only(rules):
    best = rules.candidates(parse_text("揭帝揭帝").units)[0]
    assert best.text == "gate gate" and best.source == "rule"
    assert best.syllables[0][0] == "揭" and best.syllables[0][1] == "ga"


def test_six_syllable_rules_only(rules):
    for text in ("唵麼抳鉢訥銘(二合)吽", "唵嘛呢叭咪吽"):
        top = [c.text for c in rules.candidates(parse_text(text).units, top=3)]
        assert "oṃ maṇipadme hūṃ" in top, (text, top)


def test_phrases(rules):
    assert rules.candidates(parse_text("怛姪他").units)[0].text == "tadyathā"
    assert rules.candidates(parse_text("莎訶").units)[0].text == "svāhā"


def test_without_lexicon_still_works():
    r = Reconstructor(None, model=PhoneticModel())
    c = r.candidates(parse_text("揭帝").units)
    assert c and "未安裝字典" in c[0].rationale


# --- 已知對照 -----------------------------------------------------------------

def test_reference_match_and_citation():
    m = ReferenceMatcher()
    c = m.match("揭帝揭帝")[0]
    assert c.text == "gate gate" and c.source == "reference" and "Müller" in c.rationale
    # 其他譯本的寫法（揭諦）也能對上
    assert m.match("揭諦揭諦")[0].text == "gate gate"


def test_reference_partial_line():
    c = ReferenceMatcher().match("麼抳鉢訥銘")[0]
    assert c.text.replace(" ", "") == "maṇipadme"


def test_reference_without_sources_ignored(tmp_path):
    (tmp_path / "x.yaml").write_text("key: x\nlines:\n  - hanzi: 揭帝\n    iast: gate\n", encoding="utf-8")
    assert load_references(tmp_path) == []


def test_learned_syllables():
    table = learned_syllables(load_references())
    assert any(s == "dhi" for s, _ in table["提"])


def test_pipeline_prefers_reference(splitter):
    rc = Reconstructor(splitter)
    res = reconstruct_units(parse_text("般羅僧揭帝").units, reconstructor=rc, matcher=ReferenceMatcher())
    assert res.candidates[0].source == "reference"
    assert res.candidates[0].split == ["pāra", "saṃ", "gate"]
    assert any(c.source == "rule" for c in res.candidates)


# --- LLM（不連網，用假的 client） -------------------------------------------------

def test_llm_not_available_without_key(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "MANTRA_LLM"):
        monkeypatch.delenv(k, raising=False)
    assert llm.available() is False


def test_llm_suggest_marks_source():
    pytest.importorskip("anthropic")
    payload = {"candidates": [{"iast": "amṛta", "confidence": 0.9, "rationale": "彌利 = mṛ"}]}
    calls = {}

    def create(**kw):
        calls.update(kw)
        return SimpleNamespace(stop_reason="end_turn", model=kw["model"],
                               content=[SimpleNamespace(type="text", text=json.dumps(payload))])

    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    out = llm.suggest("阿彌利哆", ["T0368：阿彌唎哆"], [], client=fake)
    assert out[0].source == "llm" and out[0].text == "amṛta"
    assert out[0].score == pytest.approx(0.72) and "LLM 推測" in out[0].rationale
    assert calls["model"] == "claude-opus-5-5"
    assert calls["output_config"]["format"]["type"] == "json_schema"


# --- 資料庫 -------------------------------------------------------------------

def test_db_keeps_human_edits(tmp_path):
    db = DB(tmp_path / "t.db")
    db.conn.execute("INSERT INTO reconstructions (segment_id, iast, score, source, version_id, seg_idx, hanzi)"
                    " VALUES (1, 'gate gate', 1, 'human', 9, 1, '揭帝揭帝')")
    c = Candidate("kate kate", 0.5, "rule", "test")
    db.save_reconstructions(1, 9, 1, "揭帝揭帝", [c], [{"word": "kate", "stem": "", "pos": "", "grammar": "", "meaning": ""}])
    db.save_reconstructions(1, 9, 1, "揭帝揭帝", [c])
    rows = db.reconstructions(9, 1)
    assert [r["source"] for r in rows] == ["human", "rule"]
    assert json.loads(rows[1]["detail"])["text"] == "kate kate"
