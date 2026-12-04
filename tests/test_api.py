from fastapi.testclient import TestClient

from app.main import app, get_client
from app.variants import pick_probes
from app.extract import extract_dharanis


def client_with(fake):
    app.dependency_overrides[get_client] = lambda: fake
    return TestClient(app)


def test_dharanis_endpoint(fake):
    r = client_with(fake).get("/api/dharanis", params={"work": "T1060", "juan": 1}).json()
    assert len(r["dharanis"][0]["segments"]) == 82


def test_variants_finds_t1064_and_accepts_extra(fake):
    r = client_with(fake).get("/api/variants", params={"work": "T1060", "extra": "F1050"}).json()
    works = {v["work"]: v for v in r["variants"]}
    assert works["T1064"]["accepted"] and works["T1064"]["score"] > 0.9
    assert "F1050" in works and works["F1050"]["score"] > 0.45


def test_curated_endpoint_combines_everything(fake):
    r = client_with(fake).get("/api/curated/dabeizhou-T1060").json()
    assert len(r["rows"]) == 82
    row = r["rows"][2]
    assert row["method"] == "curated" and row["scripts"]["deva"]
    assert {v["work"] for v in row["versions"]} == {"T1064", "F1064", "F1050"}


def test_compare_auto_restores_unknown(fake):
    body = {"base": {"work": "F1050"}, "others": [{"work": "T1060"}]}
    r = client_with(fake).post("/api/compare", json=body).json()
    assert r["rows"][0]["method"] == "auto"
    assert r["rows"][0]["iast"].startswith("namo")


def test_translit_endpoint(fake):
    assert client_with(fake).get("/api/translit", params={"iast": "oṃ"}).json()["deva"] == "ओं"


def test_probes_skip_common(fake):
    _, gs = extract_dharanis(fake.juan_html("T1060", 1))
    probes = pick_probes(gs[0])
    assert probes and "娑婆訶" not in probes


def test_search_groups_titles_and_flags_dharanis(fake):
    r = client_with(fake).get("/api/search", params={"q": "大悲"}).json()
    assert r["titles"] and all(t["dharanis"] > 0 for t in r["titles"])
    works = {g["work"]: g for g in r["fulltext"]}
    assert works["B0194"]["dharanis"] == 0
    assert r["fulltext"][-1]["work"] == "B0194"  # 沒有咒文的排在後面
    assert r["facets"][0]["name"] == "密教部類"


def test_search_category_filter(fake):
    r = client_with(fake).get("/api/search", params={"q": "大悲", "category": "新編部類"}).json()
    assert [g["work"] for g in r["fulltext"]] == ["B0194"]


def test_segment_endpoint(fake):
    r = client_with(fake).post("/api/segment", json={"text": "揭帝　揭帝　般羅揭帝"}).json()
    assert [s["text"] for s in r["segments"]] == ["揭帝", "揭帝", "般羅揭帝"]


def test_compare_with_manual_segments(fake):
    body = {"base": {"label": "自訂", "segments": ["南無喝囉怛那哆囉夜㖿", "南無阿唎㖿婆盧羯帝爍鉢囉㖿"]},
            "others": [{"work": "F1050", "segments": ["曩謨囉怛曩怛囉夜野", "曩莫阿哩也", "嚩路枳帝濕嚩囉野"]}]}
    r = client_with(fake).post("/api/compare", json=body).json()
    assert len(r["rows"]) == 2
    assert r["rows"][1]["versions"][0]["text"] == "曩莫阿哩也 / 嚩路枳帝濕嚩囉野"


def test_variants_post_with_manual_segments(fake):
    segs = fake.versions["T1060"]["segs"]
    r = client_with(fake).post("/api/variants", json={"base": {"work": "T1060", "segments": segs}}).json()
    assert any(v["work"] == "T1064" and v["accepted"] for v in r["variants"])


def test_variants_use_title_hint_across_transcription_styles(fake):
    r = client_with(fake).get("/api/variants", params={"work": "F1064"}).json()
    assert r["title_hint"] == "大悲心陀羅尼"
    works = {v["work"] for v in r["variants"] if v["accepted"]}
    assert {"T1060", "T1064", "F1050"} <= works
