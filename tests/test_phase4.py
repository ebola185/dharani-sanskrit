"""Phase 4：字典匯入、詞法分析、連音反向拆解。

使用 tests/fixtures/mw_subset.txt（Monier-Williams 的小片段）建立測試字典，不需網路。
"""

from pathlib import Path

import pytest

from mantra.morphology.analyzer import Analyzer, pausa_forms
from mantra.morphology.lexicon import Lexicon, build_lexicon, k2_parts, slp1_to_iast
from mantra.sandhi.rules import RULES, rules_at
from mantra.sandhi.splitter import SandhiSplitter

FIX = Path(__file__).parent / "fixtures" / "mw_subset.txt"


@pytest.fixture(scope="module")
def lex(tmp_path_factory) -> Lexicon:
    db = tmp_path_factory.mktemp("lex") / "mw.sqlite"
    n = build_lexicon(FIX, db)
    assert n > 100
    return Lexicon(db)


@pytest.fixture(scope="module")
def an(lex) -> Analyzer:
    return Analyzer(lex)


@pytest.fixture(scope="module")
def sp(an) -> SandhiSplitter:
    return SandhiSplitter(an)


# --- 字典 -------------------------------------------------------------------

def test_slp1_to_iast():
    assert slp1_to_iast("pAragata") == "pāragata"
    assert slp1_to_iast("saMgata") == "saṃgata"
    assert slp1_to_iast("hf") == "hṛ"


def test_k2_parts():
    assert k2_parts("sa/M-gata") == ["saṃ", "gata"]
    assert k2_parts("maRi—padma") == ["maṇi", "padma"]


def test_lookup_genders(lex):
    gata = lex.lookup("gata")
    assert gata and any(e.genders == {"m", "f", "n"} for e in gata)
    assert any(e.is_indeclinable for e in lex.lookup("svāhā"))
    assert any(e.is_indeclinable for e in lex.lookup("sam"))
    # 沒有 <info lex> 時，從字義開頭的 mfn. 判斷
    assert any(e.genders == {"m", "f", "n"} for e in lex.lookup("arhat"))


def test_verb_forms(lex):
    assert ("hṛ", "1", "P") in lex.verb_forms("harati")
    assert any(r[0] == "dhṛ" for r in lex.verb_forms("dharati"))


# --- 詞法分析 -----------------------------------------------------------------

def _stems(results):
    return [(a.stem, a.pos) for a in results]


def test_gate_lists_locative_and_vocative(an):
    res = an.analyze("gate")
    stems = _stems(res)
    assert ("gata", "分詞") in stems and ("gatā", "分詞") in stems
    gata = next(a for a in res if a.stem == "gata")
    gata_f = next(a for a in res if a.stem == "gatā")
    assert "處格單數" in gata.grammar and "√gam" in gata.grammar
    assert "呼格單數" in gata_f.grammar
    assert gata.zh  # 中文簡釋


def test_mantra_words_first(an):
    for w, key in [("oṃ", "oṃ"), ("om", "oṃ"), ("hūṃ", "hūṃ"), ("svāhā", "svāhā"),
                   ("namo", "namaḥ"), ("phaṭ", "phaṭ"), ("tadyathā", "tadyathā")]:
        best = an.best(w)
        assert best.pos == "咒語用語" and best.stem == key, w
        assert best.source == "mantra-table"


def test_svaha_keeps_dictionary_readings(an):
    pos = {a.pos for a in an.analyze("svāhā")}
    assert {"咒語用語", "不變詞", "名詞"} <= pos


def test_dative_forms(an):
    b = an.analyze("bhagavate")
    assert any(a.stem == "bhagavat" and "與格單數" in a.grammar for a in b)
    r = an.analyze("ratnatrayāya")
    assert any(a.stem == "ratnatraya" and "與格單數" in a.grammar for a in r)


def test_locative_maṇipadme(an):
    assert any(a.stem == "maṇipadma" and "處格單數" in a.grammar for a in an.analyze("maṇipadme"))


def test_verbs(an):
    assert any(a.stem == "√hṛ" and "命令式" in a.grammar for a in an.analyze("hara"))
    assert any(a.stem == "√dhṛ" and "命令式" in a.grammar for a in an.analyze("dhara"))
    assert any(a.stem == "√kṛ" for a in an.analyze("kuru"))
    assert any(a.stem == "√hṛ" and "現在式" in a.grammar for a in an.analyze("harati"))


def test_unknown_word(an):
    assert an.analyze("huru") == ()


def test_pausa_forms():
    forms = dict(pausa_forms("namo"))
    assert "namaḥ" in forms
    assert "gacchat" in dict(pausa_forms("gacchad"))


def test_analyzer_without_lexicon():
    a = Analyzer(None)
    assert a.best("svāhā").pos == "咒語用語"
    assert a.analyze("gate") == ()


# --- 連音拆解 -----------------------------------------------------------------

def test_rules_cover_spec():
    names = " ".join(r.name for r in RULES)
    for frag in ["a + a → ā", "a + i → e", "a + u → o", "a + e → ai", "→ y + 母音", "→ v + 母音",
                 "-t + 有聲音 → -d", "-t + 鼻音 → -n", "-m + 子音 → -ṃ", "-aḥ + 有聲子音 → -o"]:
        assert frag in names, frag


def test_rules_at_conditions():
    # -o 只有後接有聲子音時才能還原成 -aḥ
    assert any(r.left == "aḥ" for r in rules_at("namoratna", 3))
    assert not any(r.left == "aḥ" and r.surface == "o" and r.cond == "voiced_cons"
                   for r in rules_at("namotra", 3))


def test_heart_sutra_parasamgate(sp):
    best = sp.split("pārasaṃgate")[0]
    assert best.fine == ["pāra", "saṃ", "gate"]
    assert any("saṃ" in r for r in best.fine_rules)


def test_heart_sutra_whole(sp):
    out = [sp.split(w)[0] for w in "gate gate pāragate pārasaṃgate bodhi svāhā".split()]
    assert [str(x) for x in out] == ["gate", "gate", "pāra + gate", "pāra + saṃ + gate", "bodhi", "svāhā"]


def test_joined_words(sp):
    assert sp.split("bodhisvāhā")[0].words == ["bodhi", "svāhā"]
    best = sp.split("namoratnatrayāya")[0]
    assert best.words[0] in ("namaḥ", "namo") and best.words[1] == "ratnatrayāya"
    assert sp.split("oṃmaṇipadmehūṃ")[0].words == ["oṃ", "maṇipadme", "hūṃ"]


def test_visarga_rule_reported(sp):
    res = sp.split("namobhagavate")
    assert res[0].words[1] == "bhagavate" and res[0].words[0] in ("namo", "namaḥ")
    assert res[0].spaced == "namo bhagavate"
    restored = next(r for r in res if r.words[0] == "namaḥ")
    assert any("-aḥ + 有聲子音 → -o" in r for r in restored.rules)


def test_top3_and_reduplication(sp):
    res = sp.split("pārasaṃgate")
    assert 1 <= len(res) <= 3
    assert len({tuple(r.fine or r.words) for r in res}) == len(res)
    huru = sp.split("huruhuru")[0]
    assert huru.words == ["huru", "huru"] and huru.unknown == ["huru", "huru"]


def test_suffix_not_split(sp):
    assert sp.split("bhagavate")[0].fine == ["bhagavate"]
