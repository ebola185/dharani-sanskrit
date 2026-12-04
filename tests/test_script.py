"""Phase 2：轉寫模組。每個 IAST 字母都有注音、天城體、悉曇體的對應測試。

預期值依 Unicode 字表（Devanagari U+0900–097F、Siddham U+11580–115FF）手寫，
不是由程式產生，用來獨立驗證轉寫套件。
"""

import pytest

from mantra.script import syllable_string, to_devanagari, to_siddham, to_zhuyin, transliterate
from mantra.script.iast import normalize

# (IAST, 注音, 天城體, 悉曇體碼位)
VOWELS = [
    ("a", "ㄚ", "अ", [0x11580]),
    ("ā", "ㄚˉ", "आ", [0x11581]),
    ("i", "ㄧ", "इ", [0x11582]),
    ("ī", "ㄧˉ", "ई", [0x11583]),
    ("u", "ㄨ", "उ", [0x11584]),
    ("ū", "ㄨˉ", "ऊ", [0x11585]),
    ("ṛ", "ㄖ˞", "ऋ", [0x11586]),
    ("ṝ", "ㄖ˞ˉ", "ॠ", [0x11587]),
    ("ḷ", "ㄌ˞", "ऌ", [0x11588]),
    ("ḹ", "ㄌ˞ˉ", "ॡ", [0x11589]),
    ("e", "ㄝ", "ए", [0x1158A]),
    ("ai", "ㄞ", "ऐ", [0x1158B]),
    ("o", "ㄛ", "ओ", [0x1158C]),
    ("au", "ㄠ", "औ", [0x1158D]),
]

# (子音, 注音, 天城體（含固有 a）, 悉曇碼位)
CONSONANTS = [
    ("k", "ㄍ", "क", 0x1158E), ("kh", "ㄎ", "ख", 0x1158F), ("g", "ㆣ", "ग", 0x11590),
    ("gh", "ㆣʰ", "घ", 0x11591), ("ṅ", "ㄫ", "ङ", 0x11592),
    ("c", "ㄐ", "च", 0x11593), ("ch", "ㄑ", "छ", 0x11594), ("j", "ㆢ", "ज", 0x11595),
    ("jh", "ㆢʰ", "झ", 0x11596), ("ñ", "ㄬ", "ञ", 0x11597),
    ("ṭ", "ㄉ˳", "ट", 0x11598), ("ṭh", "ㄊ˳", "ठ", 0x11599), ("ḍ", "ㄉˬ˳", "ड", 0x1159A),
    ("ḍh", "ㄉˬ˳ʰ", "ढ", 0x1159B), ("ṇ", "ㄋ˳", "ण", 0x1159C),
    ("t", "ㄉ", "त", 0x1159D), ("th", "ㄊ", "थ", 0x1159E), ("d", "ㄉˬ", "द", 0x1159F),
    ("dh", "ㄉˬʰ", "ध", 0x115A0), ("n", "ㄋ", "न", 0x115A1),
    ("p", "ㄅ", "प", 0x115A2), ("ph", "ㄆ", "फ", 0x115A3), ("b", "ㆠ", "ब", 0x115A4),
    ("bh", "ㆠʰ", "भ", 0x115A5), ("m", "ㄇ", "म", 0x115A6),
    ("y", "ㄧ", "य", 0x115A7), ("r", "ㄖ", "र", 0x115A8), ("l", "ㄌ", "ल", 0x115A9),
    ("v", "ㄨ", "व", 0x115AA),
    ("ś", "ㄒ", "श", 0x115AB), ("ṣ", "ㄕ", "ष", 0x115AC), ("s", "ㄙ", "स", 0x115AD),
    ("h", "ㄏ", "ह", 0x115AE),
]

# 子音後的母音符號：(母音, 天城體符號, 悉曇符號碼位)
VOWEL_SIGNS = [
    ("ā", "ा", 0x115AF), ("i", "ि", 0x115B0), ("ī", "ी", 0x115B1),
    ("u", "ु", 0x115B2), ("ū", "ू", 0x115B3), ("ṛ", "ृ", 0x115B4),
    ("ṝ", "ॄ", 0x115B5), ("e", "े", 0x115B8), ("ai", "ै", 0x115B9),
    ("o", "ो", 0x115BA), ("au", "ौ", 0x115BB),
]


def cps(s: str) -> list[int]:
    return [ord(c) for c in s]


@pytest.mark.parametrize("iast,zy,deva,sidd", VOWELS)
def test_independent_vowels(iast, zy, deva, sidd):
    assert to_zhuyin(iast) == zy
    assert to_devanagari(iast) == deva
    assert cps(to_siddham(iast)) == sidd


@pytest.mark.parametrize("c,zy,deva,sidd", CONSONANTS)
def test_consonants_with_inherent_a(c, zy, deva, sidd):
    assert to_zhuyin(c + "a") == zy + "ㄚ"
    assert to_devanagari(c + "a") == deva
    assert cps(to_siddham(c + "a")) == [sidd]


@pytest.mark.parametrize("c,zy,deva,sidd", CONSONANTS)
def test_consonants_final_with_virama(c, zy, deva, sidd):
    assert to_devanagari("a" + c) == "अ" + deva + "्"
    assert cps(to_siddham("a" + c)) == [0x11580, sidd, 0x115BF]
    assert to_zhuyin("a" + c) == "ㄚ" + zy  # 詞尾子音併入前一音節


@pytest.mark.parametrize("v,deva_sign,sidd_sign", VOWEL_SIGNS)
def test_vowel_signs(v, deva_sign, sidd_sign):
    assert to_devanagari("k" + v) == "क" + deva_sign
    assert cps(to_siddham("k" + v)) == [0x1158E, sidd_sign]


def test_anusvara_visarga_candrabindu():
    assert to_devanagari("kaṃ") == "कं"
    assert to_devanagari("kaḥ") == "कः"
    assert to_devanagari("kam̐") == "कँ"
    assert cps(to_siddham("kaṃ")) == [0x1158E, 0x115BD]
    assert cps(to_siddham("kaḥ")) == [0x1158E, 0x115BE]
    assert cps(to_siddham("kam̐")) == [0x1158E, 0x115BC]
    assert to_zhuyin("kaṃ") == "ㄍㄚㄥ"
    assert to_zhuyin("kaḥ") == "ㄍㄚㄏ"


def test_om():
    assert to_devanagari("oṃ") == "ॐ"
    assert to_devanagari("oṃ", om_ligature=False) == "ओं"
    assert cps(to_siddham("oṃ")) == [0x1158C, 0x115BC]  # 悉曇慣例：o + candrabindu


def test_spec_example_paragate():
    # CLAUDE.md 第 6 節的範例
    assert to_zhuyin("pāragate") == "ㄅㄚˉ ㄖㄚ ㆣㄚ ㄉㄝ"
    assert to_devanagari("pāragate") == "पारगते"
    assert to_siddham("pāragate") == "𑖢𑖯𑖨𑖐𑖝𑖸"


def test_heart_sutra_mantra():
    r = transliterate("gate gate pāragate pārasaṃgate bodhi svāhā", ["deva", "siddham", "zhuyin"])
    assert r["deva"] == "गते गते पारगते पारसंगते बोधि स्वाहा"
    assert r["siddham"] == "𑖐𑖝𑖸 𑖐𑖝𑖸 𑖢𑖯𑖨𑖐𑖝𑖸 𑖢𑖯𑖨𑖭𑖽𑖐𑖝𑖸 𑖤𑖺𑖠𑖰 𑖭𑖿𑖪𑖯𑖮𑖯"
    assert r["zhuyin"].endswith("ㄙㄨㄚˉ ㄏㄚˉ")


@pytest.mark.parametrize(
    "text,expected",
    [
        ("pāragate", "pā ra ga te"),
        ("pārasaṃgate", "pā ra saṃ ga te"),
        ("maṇipadme", "ma ṇi pad me"),
        ("tadyathā", "tad ya thā"),
        ("ratnatrayāya", "rat na tra yā ya"),
        ("vajra", "va jra"),
        ("mantra", "man tra"),
        ("buddhāya", "bud dhā ya"),
        ("svāhā", "svā hā"),
        ("phaṭ", "phaṭ"),
        ("hrīḥ", "hrīḥ"),
        ("oṃ maṇipadme hūṃ", "oṃ / ma ṇi pad me / hūṃ"),
    ],
)
def test_syllabification(text, expected):
    assert syllable_string(text) == expected


def test_normalize_variants():
    assert normalize("Oṁ") == "oṃ"
    assert normalize("r̥") == "ṛ"
    # 分解形式（a + 組合長音符）也能處理
    assert normalize("pāragate") == "pāragate"


def test_anusvara_assimilation(tmp_path):
    import yaml

    from mantra.paths import CONFIG_DIR
    from mantra.script.zhuyin import load_map

    m = yaml.safe_load((CONFIG_DIR / "zhuyin_map.yaml").read_text(encoding="utf-8"))
    m["anusvara_assimilation"] = True
    p = tmp_path / "z.yaml"
    p.write_text(yaml.safe_dump(m, allow_unicode=True), encoding="utf-8")
    load_map.cache_clear()
    assert to_zhuyin("saṃbodhi", map_path=str(p)).split()[0] == "ㄙㄚㄇ"
    assert to_zhuyin("saṃdhi", map_path=str(p)).split()[0] == "ㄙㄚㄋ"
    assert to_zhuyin("saṃgate", map_path=str(p)).split()[0] == "ㄙㄚㄥ"
    load_map.cache_clear()


def test_unknown_target():
    with pytest.raises(ValueError):
        transliterate("oṃ", ["klingon"])


def test_cli_transliterate():
    from typer.testing import CliRunner

    from mantra.cli import app

    r = CliRunner().invoke(app, ["transliterate", "gate gate pāragate", "--to", "zhuyin,deva"])
    assert r.exit_code == 0
    assert "ㆣㄚ ㄉㄝ / ㆣㄚ ㄉㄝ / ㄅㄚˉ ㄖㄚ ㆣㄚ ㄉㄝ" in r.output
    assert "गते गते पारगते" in r.output


def test_default_map_has_no_combining_marks():
    """組合附加符號疊在注音上，在 Windows 會顯示成方框，預設表不使用。"""
    import unicodedata

    from mantra.script.zhuyin import load_map

    m = load_map()
    for table in ("vowels", "consonants", "modifiers"):
        for k, v in m[table].items():
            assert not any(unicodedata.combining(ch) for ch in v), (k, v)
