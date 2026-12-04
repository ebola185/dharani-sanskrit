import json
from pathlib import Path

from app.align import project, similarity
from app.restore import propose_iast, restore_phrase

V = json.loads((Path(__file__).parent / "fixtures" / "versions.json").read_text("utf-8"))


def test_similarity_across_transcription_styles():
    assert similarity("婆盧羯帝爍鉢囉㖿", "嚩路枳帝濕嚩囉野") > 0.8
    assert similarity("婆盧羯帝爍鉢囉㖿", "娑婆訶") < 0.5


def test_project_t1064_is_one_to_one_at_start():
    rows = project(V["T1060"]["segs"], V["T1064"]["segs"])
    assert rows[0]["text"] == "南無喝囉怛娜哆囉夜㖿"
    assert rows[16]["text"] == "摩罰恃豆"


def test_project_f1050_handles_split_phrases():
    rows = project(V["T1060"]["segs"], V["F1050"]["segs"])
    assert rows[0]["text"] == "曩謨囉怛曩 / 怛囉夜野"
    assert rows[2]["text"] == "嚩路枳帝濕嚩囉野"
    assert rows[42]["text"] == "娑囉娑囉"


def test_propose_with_conjunct_notes():
    assert propose_iast("嚩路枳帝濕嚩囉野", [{"pos": 6, "text": "二合"}])["iast"] == "valokiteśvaraya"
    assert propose_iast("曩莫塞訖哩怛嚩", [{"pos": 5, "text": "三合"}, {"pos": 7, "text": "二合"}])["iast"] == "namaḥskṛtva"


def test_restore_prefers_curated():
    r = restore_phrase("摩訶迦盧尼迦㖿")
    assert r["method"] == "curated" and r["iast"] == "mahākāruṇikāya"
    r = restore_phrase("嚩日囉")
    assert r["method"] == "auto" and r["confidence"] == 1
