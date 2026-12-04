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
