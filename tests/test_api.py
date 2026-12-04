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
