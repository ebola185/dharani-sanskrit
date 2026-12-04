"""Phase 6：HTML 報告與人工修正。"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

import mantra.report.html as rh
from mantra.db import DB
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
    rh._tools.cache_clear()
    orig = rh._tools
    rh._tools = lambda: (an, SandhiSplitter(an))
    yield
    rh._tools = orig


def _units(text, lb_page="0848c"):
    us = parse_text(text).units
    for i, u in enumerate(us):
        u.lb = f"{lb_page}{21 + i // 8:02d}"
    return us


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "m.db")
    d.upsert_work("T0251", "般若波羅蜜多心經", "唐 玄奘譯", "唐", "T08")
    d.upsert_work("T0252", "普遍智藏般若波羅蜜多心經", "唐 法月重譯", "唐", "T08")
    mid = d.add_mantra("般若心經咒", ["心經咒"])
    v1 = d.add_version(mid, work="T0251", juan=1, lb_start="0848c21", lb_end="0848c22",
                  citation="CBETA T08, no. 251, p. 848c21-22",
                  units=_units("揭帝揭帝　般羅揭帝　般羅僧揭帝　菩提僧莎訶"), score=1, found_by="種子")
    v2 = d.add_version(mid, work="T0252", juan=1, lb_start="0849b14", lb_end="0849b15",
                  citation="CBETA T08, no. 252, p. 849b14-15",
                  units=_units("揭諦揭諦　波羅揭諦　波羅僧揭諦　菩提莎婆訶", "0849b"), score=0.9, found_by="特徵片段")
    d.set_manual_splits(v1, "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提僧莎訶")
    d.set_manual_splits(v2, "揭諦揭諦|波羅揭諦|波羅僧揭諦|菩提莎婆訶")
    d.mid = mid
    return d


def test_build_report_contents(db):
    data = rh.build_report(db, db.mid)
    segs = data["segments"]
    assert [s.hanzi for s in segs] == ["揭帝揭帝", "般羅揭帝", "般羅僧揭帝", "菩提僧莎訶"]
    s3 = segs[2]
    assert s3.chosen["text"] == "pārasaṃgate" and s3.chosen["source"] == "reference"
    assert s3.split == ["pāra", "saṃ", "gate"]
    assert s3.deva == "पारसंगते" and s3.siddham and s3.zhuyin
    assert s3.citation.startswith("CBETA T08, no. 251, p. 848c")
    assert [v["name"] for v in s3.versions] == ["T0251", "T0252"]
    gate = next(w for w in segs[0].words if w.word == "gate")
    assert any("處格" in r["grammar"] for r in gate.readings)
    assert any("呼格" in r["grammar"] for r in gate.readings)  # 呼格／處格兩種解析都列出
    assert data["full_iast"] == "gate gate pāragate pārasaṃgate bodhi svāhā"
    assert data["any_computed"]


def test_render_html(db):
    html = rh.render_report(rh.build_report(db, db.mid))
    assert "@font-face" in html and "Noto Sans Siddham" in html
    assert "CC BY-NC-SA 3.0 TW" in html and "Müller" in html
    assert "學術推測" in html and "第 4 句" in html
    assert "<script" not in html
    small = rh.render_report(rh.build_report(db, db.mid), embed_fonts=False)
    assert "fonts.googleapis.com" in small and len(small) < len(html) / 5


def test_human_edit_takes_precedence(db):
    rh.build_report(db, db.mid)  # 產生分句（segments）
    v = db.versions(db.mid)[0]
    db.save_reconstructions(None, v["id"], 4, "菩提僧莎訶", [Candidate("bodhisaṃ svāhā", 0.8, "rule", "r")])
    db.add_human_reconstruction(None, v["id"], 4, "菩提僧莎訶", "bodhi svāhā", "依 Conze")
    s4 = rh.build_report(db, db.mid)["segments"][3]
    assert s4.chosen["source"] == "human" and s4.chosen["text"] == "bodhi svāhā"
    assert s4.chosen["rationale"] == "依 Conze"
    assert s4.others[0]["text"] == "bodhisaṃ svāhā"


def test_edit_and_report_cli(db, tmp_path, monkeypatch):
    from mantra import cli

    runner = CliRunner()
    out = tmp_path / "r.html"
    import mantra.db as mdb

    orig_init = mdb.DB.__init__
    monkeypatch.setattr(mdb.DB, "__init__", lambda self, path=None: orig_init(self, path or db.path))
    r = runner.invoke(cli.app, ["report", str(db.mid), "-o", str(out)])
    assert r.exit_code == 0, r.output
    assert out.exists() and "般若心經咒" in out.read_text(encoding="utf-8")
    seg_id = db.segments(db.versions(db.mid)[0]["id"])[1]["id"]
    r = runner.invoke(cli.app, ["edit", str(seg_id), "--iast", "pāra gate", "--note", "測試"])
    assert r.exit_code == 0 and "pāra gate" in r.output
    rows = mdb.DB(db.path).reconstructions(db.versions(db.mid)[0]["id"], 2)
    assert rows[0]["source"] == "human"
    r = runner.invoke(cli.app, ["edit", str(seg_id), "--undo"])
    assert r.exit_code == 0 and "已撤銷" in r.output
    edits = mdb.DB(db.path).edits()
    assert [e["note"] for e in edits][-2:] == ["測試", "撤銷"]
