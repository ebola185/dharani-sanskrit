"""CBETA 連線實測（預設略過；用 `pytest -m network` 執行）。"""

import httpx
import pytest

from mantra.cbeta import endpoints as ep

pytestmark = pytest.mark.network


def _get(url, **params):
    return httpx.get(url, params=params, headers={"User-Agent": ep.USER_AGENT}, timeout=20)


def test_search_heart_sutra_mantra():
    data = _get(ep.SEARCH, q="揭帝揭帝", rows=20).json()
    assert "T0251" in {r["work"] for r in data["results"]}


def test_kwic_keeps_interlinear_notes():
    data = _get(ep.KWIC, q="麼抳鉢訥銘", work="T1050", juan=4, around=15).json()
    assert any("(二合" in r["kwic"] for r in data["results"])


def test_xml_p5_fallback():
    r = _get(f"{ep.XML_P5_RAW}/T/T08/T08n0251.xml")
    assert r.status_code == 200 and "T08n0251" in r.text


def test_client_fetch_via_api(tmp_path):
    from mantra.cbeta.client import CbetaClient
    from mantra.cbeta.http import CachedHttp

    client = CbetaClient(CachedHttp(tmp_path / "c.sqlite"), volumes_file=tmp_path / "v.yaml")
    j = client.fetch("T1050", 4, source="api")
    assert "「唵(引)麼抳鉢訥銘(二合引)吽(引)」" in [p.text() for p in j.dharanis()]
    assert j.vol == "T20"


def test_client_search_with_context(tmp_path):
    from mantra.cbeta.client import CbetaClient
    from mantra.cbeta.http import CachedHttp

    client = CbetaClient(CachedHttp(tmp_path / "c.sqlite"), volumes_file=tmp_path / "v.yaml")
    total, hits = client.search("揭帝揭帝", rows=10)
    t0251 = next(h for h in hits if h.work == "T0251")
    assert t0251.contexts and t0251.contexts[0][0] == "0848c21"
