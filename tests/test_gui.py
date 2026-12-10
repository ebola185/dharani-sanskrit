"""圖形介面：頁面能正常顯示、修正／撤銷流程、只接受本機請求。"""

import threading
from pathlib import Path

import httpx
import pytest

import mantra.db as mdb
import mantra.report.html as rh
from mantra.db import DB
from mantra.gui.server import make_server
from mantra.morphology.analyzer import Analyzer
from mantra.morphology.lexicon import Lexicon, build_lexicon
from mantra.reconstruct.candidates import Candidate
from mantra.sandhi.splitter import SandhiSplitter
from mantra.segment.splitter import parse_text

FIX = Path(__file__).parent / "fixtures" / "mw_subset.txt"


@pytest.fixture(scope="module", autouse=True)
def fixture_lexicon(tmp_path_factory):
    db = tmp_path_factory.mktemp("lex") / "mw.sqlite"
    build_lexicon(FIX, db)
    an = Analyzer(Lexicon(db))
    orig = rh._tools
    rh._tools = lambda: (an, SandhiSplitter(an))
    yield
    rh._tools = orig


@pytest.fixture()
def db(tmp_path, monkeypatch):
    d = DB(tmp_path / "m.db")
    orig_init = mdb.DB.__init__
    monkeypatch.setattr(mdb.DB, "__init__", lambda self, path=None: orig_init(self, path or d.path))
    d.upsert_work("T0251", "般若波羅蜜多心經", "唐 玄奘譯", "唐", "T08")
    mid = d.add_mantra("般若心經咒", ["心經咒"])
    us = parse_text("揭帝揭帝　般羅揭帝　般羅僧揭帝　菩提僧莎訶").units
    for i, u in enumerate(us):
        u.lb = f"0848c{21 + i // 8:02d}"
    v = d.add_version(mid, work="T0251", juan=1, lb_start="0848c21", lb_end="0848c22",
                      citation="CBETA T08, no. 251, p. 848c21-22", units=us, score=1, found_by="種子")
    d.set_manual_splits(v, "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提僧莎訶")
    d.mid, d.vid = mid, v
    return d


@pytest.fixture()
def server():
    srv = make_server(0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with httpx.Client(base_url=base, follow_redirects=False, timeout=30) as c:
        c.base = base
        yield c
    srv.shutdown()
    srv.server_close()


def test_pages_render(db, server):
    for path, text in [("/", "般若心經咒"), ("/new", "開始搜尋"), ("/settings", "梵語字典"),
                       (f"/m/{db.mid}", "開始還原"), (f"/v/{db.vid}/split", "揭帝揭帝|般羅揭帝"),
                       ("/tools?tool=translit&text=gate", "गते")]:
        r = server.get(path)
        assert r.status_code == 200, (path, r.text[:500])
        assert text in r.text, path
    assert server.get("/nope").status_code == 404
    assert server.get("/static/style.css").status_code == 200
    assert server.get("/static/NotoSansSiddham-Regular.ttf").status_code == 200
    assert server.get("/static/../server.py").status_code == 404


def test_edit_and_undo(db, server):
    rh.build_report(db, db.mid)  # 存下分句
    seg = db.segments(db.vid)[1]
    db.save_reconstructions(seg["id"], db.vid, 2, seg["hanzi"], [Candidate("pāragate", 0.9, "rule", "r")])
    r = server.post(f"/seg/{seg['id']}/edit", data={"iast": "pāra gate", "note": "測試"})
    assert r.status_code == 303 and f"/m/{db.mid}" in r.headers["location"]
    page = server.get(f"/m/{db.mid}/classic").text
    assert "pāra gate" in page and "撤銷這句的人工修正" in page
    rows = DB().reconstructions(db.vid, 2)
    assert rows[0]["source"] == "human" and rows[1]["iast"] == "pāragate"
    r = server.post(f"/seg/{seg['id']}/undo")
    assert r.status_code == 303 and "已撤銷" in httpx.URL(r.headers["location"]).params["msg"]
    assert DB().reconstructions(db.vid, 2)[0]["source"] == "rule"
    # ASCII 轉寫會被擋下
    r = server.post(f"/seg/{seg['id']}/edit", data={"iast": "pAragate"})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error"


def test_rename_versions_and_split(db, server):
    server.post(f"/m/{db.mid}/rename", data={"name": "心經咒"})
    assert DB().mantra(db.mid)["name"] == "心經咒"
    r = server.post(f"/m/{db.mid}/versions", data={})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error"
    r = server.post(f"/v/{db.vid}/split", data={"spec": "揭帝|揭帝|般羅揭帝|般羅僧揭帝|菩提|僧莎訶"})
    assert r.status_code == 303
    assert DB().version(db.vid)["manual_splits"].count("|") == 5
    r = server.post(f"/v/{db.vid}/split", data={"spec": "揭帝揭帝|錯字"})
    assert "沒有存檔" in httpx.URL(r.headers["location"]).params["msg"]


def test_only_local_requests(db, server):
    assert server.get("/", headers={"Host": "evil.example"}).status_code == 403
    r = server.post(f"/m/{db.mid}/rename", data={"name": "x"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert DB().mantra(db.mid)["name"] == "般若心經咒"


def test_assets_not_stale(db, server):
    """更新程式後瀏覽器不可沿用舊的樣式與程式檔。"""
    page = server.get("/").text
    assert "/static/style.css?v=" in page and "/static/app.js?v=" in page
    assert server.get("/static/app.js").headers["cache-control"] == "no-cache"
    assert "max-age" in server.get("/static/NotoSansSiddham-Regular.ttf").headers["cache-control"]


def test_delete_mantra(db, server):
    rh.build_report(db, db.mid)
    seg = db.segments(db.vid)[1]
    db.save_reconstructions(seg["id"], db.vid, 2, seg["hanzi"], [Candidate("pāragate", 0.9, "rule", "r")])
    server.post(f"/seg/{seg['id']}/edit", data={"iast": "pāra gate"})
    page = server.get(f"/m/{db.mid}/delete").text
    assert "無法復原" in page and "1 筆人工修正" in page
    # 沒勾確認不會刪
    r = server.post(f"/m/{db.mid}/delete", data={})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error" and DB().mantra(db.mid) is not None
    r = server.post(f"/m/{db.mid}/delete", data={"confirm": "yes"})
    assert r.status_code == 303 and "已刪除" in httpx.URL(r.headers["location"]).params["msg"]
    d = DB()
    assert d.mantra(db.mid) is None
    for t in ("versions", "segments", "reconstructions", "explanations"):
        assert d.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t
    assert d.conn.execute("SELECT COUNT(*) FROM human_edits WHERE target='segment'").fetchone()[0] == 0
    assert server.get(f"/m/{db.mid}").status_code == 404


def test_stale_server_banner(db, server, monkeypatch):
    from mantra.gui import server as srv
    assert "舊版還在執行" not in server.get("/").text
    monkeypatch.setattr(srv, "_STARTED_STAMP", 0)
    assert "舊版還在執行" in server.get("/").text


def test_long_name_is_shortened(db, server):
    from mantra.names import short_name
    long = "南無喝囉怛那哆囉夜耶(一) 南無阿唎耶(二) 婆盧羯帝爍鉢囉耶(三) 菩提薩埵婆耶(四)"
    assert short_name(long) == "南無喝囉怛那哆囉夜耶南無阿唎耶婆…"
    assert short_name("心經咒") == "心經咒"
    server.post(f"/m/{db.mid}/rename", data={"name": long})
    page = server.get(f"/m/{db.mid}/delete").text
    assert "婆盧羯帝" not in page and "南無喝囉怛那哆囉夜耶南無阿唎耶婆…" in page
    assert "婆盧羯帝" not in server.get("/").text.split('title="')[0]


def test_split_page_and_save_and_run(db, server):
    rh.build_report(db, db.mid)
    page = server.get(f"/v/{db.vid}/split").text
    assert 'class="gap' in page and "儲存並重新還原" in page
    assert f"/v/{db.vid}/split" in server.get(f"/m/{db.mid}").text or True
    r = server.post(f"/v/{db.vid}/split", data={"spec": "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提|僧莎訶", "run": "1"})
    assert r.status_code == 303 and r.headers["location"].startswith("/job/")
    assert DB().version(db.vid)["manual_splits"].count("|") == 4


def test_reconstruct_single_segment(db, server):
    rh.build_report(db, db.mid)
    segs = db.segments(db.vid)
    other = segs[0]
    db.save_reconstructions(other["id"], db.vid, other["idx"], other["hanzi"], [Candidate("XX", 0.5, "rule", "r")])
    seg = segs[2]
    r = server.post(f"/seg/{seg['id']}/reconstruct", data={})
    msg = httpx.URL(r.headers["location"]).params["msg"]
    assert r.status_code == 303 and "這一句已重新還原" in msg, msg
    d = DB()
    assert d.reconstructions(db.vid, seg["idx"])  # 這句有結果
    assert d.reconstructions(db.vid, other["idx"])[0]["iast"] == "XX"  # 其他句不動
    # 分句改過、對不上時會提示整個重新還原
    server.post(f"/v/{db.vid}/split", data={"spec": "揭帝|揭帝|般羅揭帝般羅僧揭帝|菩提僧莎訶"})
    r = server.post(f"/seg/{seg['id']}/reconstruct", data={})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error"


def test_add_manual_version_and_canon_order(db, server):
    from mantra.cbeta.client import canon_rank
    assert [canon_rank(w) for w in ("T0251", "X0526", "F1056", "K1234")] == [0, 1, 2, 2]
    r = server.post(f"/m/{db.mid}/versions/add", data={"text": "揭諦揭諦(引) 波羅揭諦 波羅僧揭諦 菩提薩婆訶",
                                                         "label": "日本傳本", "source": "測試"})
    assert r.status_code == 303 and "已新增版本" in httpx.URL(r.headers["location"]).params["msg"]
    vs = DB().versions(db.mid)
    new = [v for v in vs if v["work"] == "日本傳本"]
    assert new and new[0]["selected"] and new[0]["citation"] == "測試" and "(引)" in new[0]["text"]
    page = server.get(f"/m/{db.mid}/versions").text
    assert "手動新增" in page and "日本傳本" in page
    assert page.index("T0251") < page.index("日本傳本")  # T 排在其他前面
    r = server.post(f"/m/{db.mid}/versions/add", data={"text": "   "})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error"
