"""Phase 1：搜尋與抓取（用模擬的 HTTP 回應，不需連網）。"""

import json
from pathlib import Path

import httpx
import pytest

from mantra.cbeta import endpoints as ep
from mantra.cbeta.client import CbetaClient, find_in_paragraph, normalize_work
from mantra.cbeta.http import CachedHttp, FetchError
from mantra.cbeta.parser import parse_xml_p5

FIX = Path(__file__).parent / "fixtures"

SEARCH_JSON = {
    "query_string": "揭帝揭帝", "num_found": 6, "results": [
        {"work": "T0251", "juan": 1, "title": "般若波羅蜜多心經", "byline": "唐 玄奘譯",
         "time_dynasty": "唐", "file": "T08n0251", "term_hits": 1},
    ],
}
KWIC_JSON = {"num_found": 1, "results": [
    {"vol": "T08", "lb": "0848c21", "kwic": "即說咒曰：「揭帝　揭帝　般羅揭帝　般羅僧揭帝　菩提　莎婆訶」"}]}
WORKS_JSON = {"num_found": 1, "results": [
    {"work": "T0251", "title": "般若波羅蜜多心經", "vol": "T08", "byline": "唐 玄奘譯", "time_dynasty": "唐"}]}


def make_client(tmp_path, handler, **kw):
    sleeps = []
    http = CachedHttp(tmp_path / "cache.sqlite", transport=httpx.MockTransport(handler),
                      sleep=sleeps.append, **kw)
    client = CbetaClient(http, volumes_file=tmp_path / "vols.yaml")
    return client, http, sleeps


def api_handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.startswith(ep.KWIC):
        return httpx.Response(200, json=KWIC_JSON)
    if url.startswith(ep.SEARCH):
        return httpx.Response(200, json=SEARCH_JSON)
    if url.startswith(ep.WORKS):
        return httpx.Response(200, json=WORKS_JSON)
    if url.startswith(ep.JUANS):
        html = (FIX / "api_T0251_j1_excerpt.html").read_text(encoding="utf-8")
        return httpx.Response(200, json={"num_found": 1, "results": [html]})
    return httpx.Response(404)


def offline_api_handler(request: httpx.Request) -> httpx.Response:
    if request.url.host == "cbdata.dila.edu.tw":
        raise httpx.ConnectError("blocked")
    if request.url.path.endswith("T08n0251.xml"):
        return httpx.Response(200, content=(FIX / "T08n0251.xml").read_bytes())
    return httpx.Response(404)


def test_normalize_work():
    assert normalize_work("t251") == "T0251"
    assert normalize_work("T1064") == "T1064"
    with pytest.raises(ValueError):
        normalize_work("心經")


def test_search_returns_hits_with_context(tmp_path):
    client, _, _ = make_client(tmp_path, api_handler)
    total, hits = client.search("揭帝揭帝")
    assert total == 6
    h = hits[0]
    assert (h.work, h.juan, h.vol, h.dynasty) == ("T0251", 1, "T08", "唐")
    assert h.contexts[0][0] == "0848c21"
    assert "般羅僧揭帝" in h.contexts[0][1]


def test_requests_are_cached_and_throttled(tmp_path):
    client, http, sleeps = make_client(tmp_path, api_handler)
    client.search("揭帝揭帝")
    n = http.network_requests
    assert n == 2  # search + kwic
    assert sleeps and all(0 < s <= ep.MIN_INTERVAL_SECONDS for s in sleeps)  # 同主機第二次請求前有等待
    client.search("揭帝揭帝")
    assert http.network_requests == n  # 第二次全部讀快取


def test_offline_mode_uses_cache_only(tmp_path):
    client, http, _ = make_client(tmp_path, api_handler)
    client.search("揭帝揭帝")
    http.offline = True
    client.search("揭帝揭帝")  # 有快取，不會出錯
    with pytest.raises(FetchError):
        client.search("唵")


def test_fetch_via_api(tmp_path):
    client, _, _ = make_client(tmp_path, api_handler)
    j = client.fetch("T0251", 1)
    assert j.source == "api"
    assert (j.vol, j.byline, j.dynasty) == ("T08", "唐 玄奘譯", "唐")
    assert j.dharanis()[0].text() == "「揭帝　揭帝　般羅揭帝　般羅僧揭帝　菩提　莎婆訶」"


def test_fetch_falls_back_to_github_xml(tmp_path):
    client, _, _ = make_client(tmp_path, offline_api_handler, retries=1)
    (tmp_path / "vols.yaml").write_text("T0251: T08\n", encoding="utf-8")
    j = client.fetch("T0251", 1)
    assert j.source == "xml-p5"
    assert j.source_url.endswith("/T/T08/T08n0251.xml")
    assert "改用 GitHub" in " ".join(client.log)
    assert j.apparatus["0848007"].lem.text == "莎婆"


def test_fetch_without_volume_gives_clear_message(tmp_path):
    client, _, _ = make_client(tmp_path, offline_api_handler, retries=1)
    with pytest.raises(FetchError, match="--vol"):
        client.fetch("T0251", 1)


def test_retry_on_server_error(tmp_path):
    calls = []

    def flaky(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json=WORKS_JSON)

    client, _, sleeps = make_client(tmp_path, flaky)
    assert client.work_info("T0251")["vol"] == "T08"
    assert len(calls) == 3


def test_volume_is_remembered(tmp_path):
    client, _, _ = make_client(tmp_path, api_handler)
    client.work_info("T0251")
    assert "T0251: T08" in (tmp_path / "vols.yaml").read_text(encoding="utf-8")


def test_local_search_ignores_notes(tmp_path):
    vol_dir = tmp_path / "xml" / "T" / "T20"
    vol_dir.mkdir(parents=True)
    (vol_dir / "T20n1050.xml").write_bytes((FIX / "T20n1050.xml").read_bytes())
    client = CbetaClient(CachedHttp(tmp_path / "c.sqlite", offline=True), xml_dir=tmp_path / "xml",
                         volumes_file=tmp_path / "v.yaml")
    hits = client.search_local("麼抳鉢訥銘")
    assert hits and hits[0].work == "T1050" and hits[0].juan == 4
    lbs = [lb for lb, _ in hits[0].contexts]
    assert "0062c24" in lbs
    assert any("(二合引)" in ctx for _, ctx in hits[0].contexts)


def test_find_in_paragraph_skips_punctuation():
    j = parse_xml_p5((FIX / "T08n0251.xml").read_bytes(), 1)
    res = find_in_paragraph(j.dharanis()[0], "揭帝揭帝")
    assert res and res[0][0] == "0848c21"
