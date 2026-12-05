"""Excel 匯出、注音寫法切換、Claude 逐句解說（假 client，不連網）。"""

import io
import json
from types import SimpleNamespace

import httpx
import pytest

import mantra.settings as st
from mantra.reconstruct import llm
from mantra.reconstruct.candidates import Candidate
from mantra.script import transliterate
from mantra.script.zhuyin import load_map, to_zhuyin
from tests.test_gui import db, fixture_lexicon, server  # noqa: F401 — 共用 fixture

ALL_IAST = ["a", "ā", "i", "ī", "u", "ū", "e", "o", "ai", "au", "ṛ", "ṝ", "ḷ", "ḹ"]


# --- 注音寫法 ---------------------------------------------------------------------

@pytest.mark.parametrize("style", list(st.ZHUYIN_STYLES))
def test_every_style_covers_all_letters(style):
    m = load_map(st.zhuyin_map_path(style))
    std = load_map(st.zhuyin_map_path("standard"))
    for table in ("vowels", "consonants", "modifiers"):
        assert set(m[table]) == set(std[table]), (style, table)


def test_dakuten_style():
    assert to_zhuyin("gate pāragate", style="dakuten") == "ㄍﾞㄚ-ㄉㄝ ㄅㄚ~-ㄖㄚ-ㄍﾞㄚ-ㄉㄝ"
    assert to_zhuyin("maṇi", style="dakuten") == "ㄇㄚ-ㄋ.ㄧ"
    assert to_zhuyin("oṃ namaḥ", style="dakuten") == "ㄛㆬ ㄋㄚ-ㄇㄚㄏ(氣)"
    # 不指定時跟著設定走
    assert to_zhuyin("gate") == "ㆣㄚ ㄉㄝ"
    st.save(zhuyin_style="dakuten")
    assert to_zhuyin("gate") == "ㄍﾞㄚ-ㄉㄝ"
    assert transliterate("gate", ["zhuyin"], zhuyin_style="standard")["zhuyin"] == "ㆣㄚ ㄉㄝ"
    with pytest.raises(ValueError):
        st.zhuyin_map_path("nope")


# --- Claude 解說 ------------------------------------------------------------------

def _fake_client(payload, calls):
    def create(**kw):
        calls.update(kw)
        return SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5",
                               content=[SimpleNamespace(type="text", text=json.dumps(payload, ensure_ascii=False))])

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))


EXPLAIN = {"pada_patha": "pāra + sam + gate", "sandhi_breakdown": "sam + gate → saṃgate（-m 遇子音變 ṃ）",
           "morphology": "gate：√gam 過去分詞 gatā 陰性單數呼格", "meaning": "到彼岸者啊",
           "phonetic_notes": "僧 = saṃ", "suggested_iast": " pārasaṃgate ", "confidence": 1.4}


def test_prompts_carry_sandhi_rules():
    for text in (llm.SYSTEM, llm.EXPLAIN_SYSTEM):
        assert "namas+ārya→nama ārya" in text and "avagraha" in text and "Ruki" in text


def test_explain_segment_saves(db):  # noqa: F811
    pytest.importorskip("anthropic")
    import mantra.report.html as rh
    from mantra import service

    rh.build_report(db, db.mid)
    seg = db.segments(db.vid)[2]
    db.save_reconstructions(seg["id"], db.vid, 3, seg["hanzi"], [Candidate("pārasaṃgate", 0.95, "reference", "r")])
    calls = {}
    e = service.explain_segment(db, seg["id"], client=_fake_client(EXPLAIN, calls))
    assert e["suggested_iast"] == "pārasaṃgate" and e["confidence"] == 1.0
    assert "pārasaṃgate" in calls["messages"][0]["content"] and "已知對照" in calls["messages"][0]["content"]
    assert calls["output_config"]["format"]["schema"] is llm.EXPLAIN_SCHEMA
    stored = db.explanation(db.vid, 3, seg["hanzi"])
    assert stored["pada_patha"] == "pāra + sam + gate" and stored["iast"] == "pārasaṃgate"
    view = rh.build_report(db, db.mid)["segments"][2]
    assert view.explanation["meaning"] == "到彼岸者啊"
    html = rh.render_report(rh.build_report(db, db.mid), embed_fonts=False)
    assert "到彼岸者啊" in html and "LLM 推測" in html


def test_explain_errors_are_readable():
    pytest.importorskip("anthropic")

    def create(**kw):
        return SimpleNamespace(stop_reason="refusal", model="m", content=[])

    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    with pytest.raises(llm.LLMError, match="沒有回答"):
        llm.explain("揭帝", [], "gate", "規則推測", client=fake)


# --- Excel ------------------------------------------------------------------------

def test_excel_export(db):  # noqa: F811
    openpyxl = pytest.importorskip("openpyxl")
    import mantra.report.html as rh
    from mantra.report.excel import excel_bytes

    data = rh.build_report(db, db.mid)
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes(data)))
    assert wb.sheetnames == ["逐句對照", "版本清單", "說明"]
    ws = wb["逐句對照"]
    head = [c.value for c in ws[1]]
    assert head[:2] == ["句", "T0251"] and "IAST" in head and "悉曇體" in head and "Claude 解說" in head
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 4
    iast_col = head.index("IAST")
    assert rows[2][iast_col] == "pārasaṃgate" and rows[2][1] == "般羅僧揭帝"
    sidd = ws.cell(4, head.index("悉曇體") + 1)
    assert sidd.font.name == "Noto Sans Siddham" and sidd.value
    assert "CC BY-NC-SA" in " ".join(str(c.value) for row in wb["說明"].iter_rows() for c in row)


def test_gui_excel_zhuyin_and_explain(db, server, monkeypatch):  # noqa: F811
    pytest.importorskip("openpyxl")
    r = server.get(f"/m/{db.mid}/excel")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert "spreadsheetml" in r.headers["content-type"] and ".xlsx" in r.headers["content-disposition"]
    assert "濁音點寫法" in server.get("/settings").text
    server.post("/settings/zhuyin", data={"style": "dakuten"})
    assert st.load()["zhuyin_style"] == "dakuten"
    # 沒有 API 金鑰時，解說按鈕回到原頁並說明原因
    import mantra.report.html as rh

    rh.build_report(db, db.mid)
    sid = db.segments(db.vid)[0]["id"]
    monkeypatch.setattr("mantra.gui.server.llm_status", lambda: (False, "尚未設定 API 金鑰"))
    r = server.post(f"/seg/{sid}/explain")
    assert r.status_code == 303 and "kind=error" in r.headers["location"]


# --- 注音直書與字母對照表 -----------------------------------------------------------

def test_vertical_units_and_words():
    from mantra.script.zhuyin import vertical_units, zhuyin_words

    assert vertical_units("ㄉˬ˳ʰㄚ") == ["ㄉˬ˳ʰ", "ㄚ"]
    assert vertical_units("ㄇㄚㄏ(氣)") == ["ㄇ", "ㄚ", "ㄏ", "(氣)"]
    assert zhuyin_words("gate pāra") == [[("ga", "ㆣㄚ"), ("te", "ㄉㄝ")], [("pā", "ㄅㄚˉ"), ("ra", "ㄖㄚ")]]


def test_custom_zhuyin_overrides_and_reset():
    assert st.set_custom_zhuyin("standard", {"g": "ㄍ̬", "k": "ㄍ", "zz": "x"}) == ["g"]
    assert to_zhuyin("gate") == "ㄍ̬ㄚ ㄉㄝ"
    assert to_zhuyin("gate", style="dakuten") == "ㄍﾞㄚ-ㄉㄝ"  # 只影響改的那種寫法
    st.set_custom_zhuyin("standard", {"g": ""})  # 空白＝恢復內建
    assert to_zhuyin("gate") == "ㆣㄚ ㄉㄝ"
    st.set_custom_zhuyin("standard", {"a": "ㄚ!"})
    st.reset_custom_zhuyin("standard")
    assert to_zhuyin("gate") == "ㆣㄚ ㄉㄝ"


def test_alphabet_page_and_save(db, server):  # noqa: F811
    from mantra.script.alphabet import all_letters

    page = server.get("/settings/alphabet").text
    assert "捲舌音" in page and "mūrdhanya" in page and "<svg" in page
    for letter in all_letters():
        assert f'name="z_{letter}"' in page, letter
    r = server.post("/settings/alphabet", data={"style": "standard", "z_ṭ": "ㄉ!", "z_k": "ㄍ"})
    assert r.status_code == 303 and "ṭ" in httpx.URL(r.headers["location"]).params["msg"]
    assert to_zhuyin("ṭa") == "ㄉ!ㄚ"
    server.post("/settings/alphabet", data={"style": "standard", "reset": "1"})
    assert to_zhuyin("ṭa") == "ㄉ˳ㄚ"
