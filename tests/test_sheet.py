"""工作表（Excel 式主畫面）：匯入、編輯動作、復原、匯出、網頁路由。"""
import base64
import io
import json

import httpx
import openpyxl
import pytest

from mantra import sheet
from mantra.db import DB
from tests.test_gui import db, fixture_lexicon, server  # noqa: F401（共用 fixture）


def _xlsx() -> bytes:
    """仿照使用者的版面：A=段落（合併）、B=次序、版本欄、IAST、簡譯、無標題註解欄，外加一張參考表。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "大白傘蓋咒"
    ws.append([None, "次序", "T0945《楞嚴經》", "T0944A《不空譯》", "IAST", "簡譯", None])
    ws.append(["禮敬諸佛", 1, "南無薩怛他(一)", "曩莫", "namo tathāgatāya", "禮敬如來", "注一"])
    ws.append([None, "=B2+1", "蘇伽多耶", "-", "sugatāya", "善逝", None])
    ws.append(["降伏", "=B3+1", "唵", "唵", "oṃ", "", ""])
    ws.merge_cells("A2:A3")
    ws.merge_cells("F2:F3")
    ref = wb.create_sheet("符號")
    ref.append(["符號", "說明"])
    ref.append(["(引)", "長音"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_ops_undo_export(db):  # noqa: F811
    mid, info = sheet.import_xlsx(db, _xlsx(), "測試咒")
    assert info["rows"] == 3 and info["refs"] == 1
    cs = sheet.cols(db, mid)
    kinds = [c.kind for c in cs]
    assert kinds == ["version", "version", "iast", "tr", "note"]
    rs = sheet.rows(db, mid)
    assert [r.section for r in rs] == ["禮敬諸佛", "", "降伏"]  # 段落名只記在第一列
    tr = next(c.id for c in cs if c.kind == "tr")
    assert rs[0].spans.get(tr) == 2 and (rs[1].id, tr) in sheet.covered(rs)
    assert sheet.sections(rs) == {rs[0].id: 2, rs[2].id: 1}
    iast = next(c.id for c in cs if c.kind == "iast")

    # 改一格：不需要重新載入，也不產生復原點
    res = sheet.apply_op(db, mid, {"op": "set", "row": rs[2].id, "col": iast, "text": "oṃ hūṃ"})
    assert res == {"reload": False, "text": "oṃ hūṃ"}
    # 插入列：合併格要跟著延伸；Ctrl+Z 可以整個退回，而且 id 不變
    res = sheet.apply_op(db, mid, {"op": "insert_below", "row": rs[0].id, "col": iast})
    assert res["undo"]
    after = sheet.rows(db, mid)
    assert len(after) == 4 and after[0].spans.get(tr) == 3
    sheet.apply_op(db, mid, {"op": "undo", "snap": res["undo"]})
    back = sheet.rows(db, mid)
    assert [r.id for r in back] == [r.id for r in rs] and back[0].spans.get(tr) == 2
    assert back[2].get(iast) == "oṃ hūṃ"
    with pytest.raises(sheet.SheetError):
        sheet.apply_op(db, mid, {"op": "undo", "snap": res["undo"]})  # 同一個復原點不能用兩次
    # 復原點不出現在「備份」清單
    assert all(not s["note"].startswith("undo:") for s in sheet.snapshots(db, mid))
    # 失敗的動作不留下復原點
    n = db.conn.execute("SELECT COUNT(*) FROM sheet_snapshots").fetchone()[0]
    with pytest.raises(sheet.SheetError):
        sheet.apply_op(db, mid, {"op": "delete_row", "row": 999999})
    assert db.conn.execute("SELECT COUNT(*) FROM sheet_snapshots").fetchone()[0] == n

    # 匯出：同樣的版面（段落、次序、合併格、參考表、授權說明）
    wb = openpyxl.load_workbook(io.BytesIO(sheet.export_xlsx(db, mid)))
    ws = wb.worksheets[0]
    assert ws["A1"].value == "段落" and ws["B1"].value == "次序" and ws["D1"].value == "T0944A《不空譯》"
    assert ws["A2"].value == "禮敬諸佛" and ws["D3"].value == "-"
    merged = {str(m) for m in ws.merged_cells.ranges}
    assert "A2:A3" in merged and "F2:F3" in merged
    assert "符號" in wb.sheetnames and "說明" in wb.sheetnames


def test_clean_iast():
    assert sheet.clean_iast("namo (sarva) tathāgatāya / 歸命") == "namo tathāgatāya"
    assert sheet.clean_iast("sugatâya-arhate") == "sugatāya arhate"


def test_sheet_gui_routes(db, server):  # noqa: F811
    url = "data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64," + \
        base64.b64encode(_xlsx()).decode()
    r = server.post("/import", data={"data": url, "name": "匯入測試", "filename": "a.xlsx"})
    assert r.status_code == 303, r.text[:300]
    loc = r.headers["location"]
    assert "已匯入" in httpx.URL(loc).params["msg"]
    mid = int(loc.split("/m/")[1].split("?")[0])
    page = server.get(f"/m/{mid}").text
    assert 'id="sheet"' in page and "南無薩怛他(一)" in page and "持咒" in page
    d = DB()
    rs, cs = sheet.rows(d, mid), sheet.cols(d, mid)
    iast = next(c.id for c in cs if c.kind == "iast")
    res = server.post(f"/m/{mid}/sheet/op", data={"json": json.dumps(
        {"op": "set", "row": rs[0].id, "col": iast, "text": "gate gate"})}).json()
    assert res["ok"] and "gate gate" in res["html"] and "गते" in res["html"]
    res = server.post(f"/m/{mid}/sheet/op", data={"json": json.dumps({"op": "delete_row", "row": 0})}).json()
    assert not res["ok"] and res["error"]
    assert "gate gate" in server.get(f"/m/{mid}/sheet/grid").text
    panel = server.get(f"/sheet/row/{rs[0].id}").text
    assert "गते" in panel and "南無薩怛他(一)" in panel
    # 每個詞都有辭典搜尋按鈕（sanskritdictionary.com、wisdomlib、Google）
    assert "sanskritdictionary.com/?iencoding=iast&amp;q=" in panel and "wisdomlib.org/index.php?type=search" in panel
    assert "google.com/search?hl=zh-TW" in panel
    x = server.get(f"/m/{mid}/sheet.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert server.get(f"/m/{mid}/classic").status_code == 200
    # 不是 Excel 的檔案要給清楚的錯誤
    r = server.post("/import", data={"data": "data:text/plain;base64,aGVsbG8=", "name": "x", "filename": "x.txt"})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error"


def test_claude_restore_row_and_batch(db, server, monkeypatch):  # noqa: F811
    import time

    import mantra.gui.server as gs
    from mantra.reconstruct import llm

    seen = []

    def fake_restore(versions, *, current_iast="", translation="", note="", context=None, client=None):
        seen.append((versions, current_iast, translation, context))
        return {"candidates": [{"iast": "oṃ namaḥ", "confidence": 0.8, "words": "oṃ（種子字）",
                                "rationale": "依 T0945"}], "caution": "第二字待考"}, "claude-test"

    monkeypatch.setattr(llm, "restore_row", fake_restore)
    monkeypatch.setattr(gs, "llm_status", lambda: (True, ""))
    mid, _ = sheet.import_xlsx(db, _xlsx(), "Claude 測試")
    rs, cs = sheet.rows(db, mid), sheet.cols(db, mid)
    iast = sheet.first_col(cs, "iast").id

    # 單列：送出所有版本（合併格取最上面那格）、目前 IAST、簡譯、前後文；結果存在列上，不改 IAST 格
    assert server.post(f"/sheet/row/{rs[1].id}/ai").json()["ok"]
    versions, cur, tr, ctx = seen[-1]
    assert versions == ["T0945《楞嚴經》：蘇伽多耶"] and cur == "sugatāya" and tr == "禮敬如來"
    assert ctx and ctx[0].startswith("前1 列：namo")
    d = DB()
    r1 = sheet.row(d, rs[1].id)
    assert r1.extra["ai"]["candidates"][0]["iast"] == "oṃ namaḥ" and r1.get(iast) == "sugatāya"
    assert sheet.ai_mark(r1, r1.get(iast)) == "diff"
    panel = server.get(f"/sheet/row/{rs[1].id}").text
    assert "oṃ namaḥ" in panel and "第二字待考" in panel and "填入 IAST" in panel
    assert "ai-diff" in server.get(f"/m/{mid}/sheet/grid").text

    # 批次：只還原 IAST 空白的列，並直接填入（標「AI」）；已有內容的 IAST 不動
    sheet.apply_op(d, mid, {"op": "set", "row": rs[2].id, "col": iast, "text": ""})
    r = server.post(f"/m/{mid}/sheet/ai", data={"scope": "empty", "fill": "1"})
    assert r.status_code == 303 and r.headers["location"].startswith("/job/")
    job = r.headers["location"]
    for _ in range(100):
        st = server.get(job, params={"format": "json"}).json()
        if st["status"] != "running":
            break
        time.sleep(0.05)
    assert st["status"] == "done", st
    d = DB()
    r2 = sheet.row(d, rs[2].id)
    assert r2.get(iast) == "oṃ namaḥ" and sheet.ai_mark(r2, r2.get(iast)) == "filled"
    assert sheet.row(d, rs[0].id).get(iast) == "namo tathāgatāya"
    # 手動改過之後，「AI」標記消失
    sheet.apply_op(d, mid, {"op": "set", "row": rs[2].id, "col": iast, "text": "oṃ"})
    assert sheet.ai_mark(sheet.row(d, rs[2].id), "oṃ") == "diff"
    # 沒有設定 API 金鑰時給清楚的訊息
    monkeypatch.setattr(gs, "llm_status", lambda: (False, "還沒有設定 Claude API 金鑰"))
    res = server.post(f"/sheet/row/{rs[1].id}/ai").json()
    assert not res["ok"] and "金鑰" in res["error"]


def test_restore_row_request_and_parsing():
    pytest.importorskip("anthropic")
    from types import SimpleNamespace

    from mantra.reconstruct import llm

    calls = {}
    body = {"candidates": [{"iast": " namo   ratna trayāya ", "confidence": 1.4, "words": "w", "rationale": "r"},
                           {"iast": "", "confidence": 0.2, "words": "", "rationale": ""}], "caution": ""}

    def create(**kw):
        calls.update(kw)
        return SimpleNamespace(stop_reason="end_turn", model="claude-x",
                               content=[SimpleNamespace(type="text", text=json.dumps(body, ensure_ascii=False))])

    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    res, model = llm.restore_row(["T0945：南無喝囉怛那哆囉夜耶", "T0944A：曩謨囉怛曩怛囉夜野"],
                                 current_iast="namo ratna", translation="禮敬三寶",
                                 context=["前1 列：namo buddhāya"], client=fake)
    assert model == "claude-x" and res["candidates"] == [
        {"iast": "namo ratna trayāya", "confidence": 1.0, "words": "w", "rationale": "r"}]
    msg = calls["messages"][0]["content"]
    assert "曩謨囉怛曩怛囉夜野" in msg and "namo ratna" in msg and "禮敬三寶" in msg and "namo buddhāya" in msg
    assert calls["model"] == llm.MODEL and calls["output_config"]["format"]["schema"] is llm.RESTORE_SCHEMA
    assert "Ruki" in calls["system"]
    with pytest.raises(llm.LLMError):
        llm.restore_row([], client=fake)


def test_chat_prompt_parse_and_import(db, server):  # noqa: F811
    mid, _ = sheet.import_xlsx(db, _xlsx(), "對話測試")
    rs, cs = sheet.rows(db, mid), sheet.cols(db, mid)
    iast = sheet.first_col(cs, "iast").id
    sheet.apply_op(db, mid, {"op": "set", "row": rs[2].id, "col": iast, "text": ""})
    rs = sheet.rows(db, mid)

    # 提示：包含規則、每列編號與各版本（合併格取最上面那格）、回答格式
    p = sheet.chat_prompt(rs, cs, [0, 1], "對話測試")
    assert f"#{rs[0].id}（第 1 列）" in p and f"#{rs[1].id}（第 2 列）" in p
    assert "T0945《楞嚴經》：蘇伽多耶" in p and "簡譯：禮敬如來" in p and "Ruki" in p and '"rows"' in p
    assert sheet.scope_rows(rs, cs, "empty") == [2]
    assert sheet.scope_rows(rs, cs, f"section:{rs[1].id}") == [0, 1]
    assert sheet.scope_rows(rs, cs, f"row:{rs[2].id}") == [2]

    # 解析：容許前後說明文字與 ```json 區塊、#編號、信心超出範圍
    reply = ('好的，以下是結果：\n```json\n{"rows": [{"row": "#%d", "candidates": [{"iast": " oṃ ", "confidence": 2, '
             '"words": "oṃ 種子字", "rationale": "唵"}], "caution": ""}, {"row": 999999, "candidates": '
             '[{"iast": "x", "confidence": 0.1, "words": "", "rationale": ""}], "caution": ""}]}\n```\n希望有幫助' % rs[2].id)
    parsed = sheet.parse_chat_reply(reply)
    assert parsed[rs[2].id]["candidates"][0] == {"iast": "oṃ", "confidence": 1.0, "words": "oṃ 種子字", "rationale": "唵"}
    for bad in ("沒有 JSON", '{"rows": [', '{"rows": []}'):
        with pytest.raises(sheet.SheetError):
            sheet.parse_chat_reply(bad)

    # 網頁：產生提示 → 貼回答 → 空白 IAST 填入並標 AI，未知編號略過
    page = server.get(f"/m/{mid}/sheet/chat", params={"scope": "empty"}).text
    assert "複製提示" in page and f"#{rs[2].id}" in page and "共 1 列" in page
    r = server.post(f"/m/{mid}/sheet/chat", data={"scope": "empty", "part": "1", "reply": reply, "fill": "1"})
    msg = httpx.URL(r.headers["location"]).params["msg"]
    assert r.headers["location"].startswith(f"/m/{mid}?") and "已匯入 1 列" in msg and "1 列空白的 IAST 已填入" in msg
    assert "1 個編號不在這張表" in msg
    d = DB()
    r2 = sheet.row(d, rs[2].id)
    assert r2.get(iast) == "oṃ" and sheet.ai_mark(r2, "oṃ") == "filled"
    assert r2.extra["ai"]["model"] == "Claude 對話（手動貼上）"
    assert "沒有需要還原的列" in server.get(f"/m/{mid}/sheet/chat", params={"scope": "empty"}).text
    # 格式錯誤：回到同一批並顯示原因
    r = server.post(f"/m/{mid}/sheet/chat", data={"scope": "all", "part": "1", "reply": "hello"})
    loc = httpx.URL(r.headers["location"])
    assert loc.path == f"/m/{mid}/sheet/chat" and loc.params["kind"] == "error"
    # 面板：沒有 API 也有「用 Claude 對話還原」
    assert f"/m/{mid}/sheet/chat?scope=row:{rs[0].id}" in server.get(f"/sheet/row/{rs[0].id}").text


def test_chat_batches_split():
    rs = [sheet.Row(id=i + 1, pos=i, section="", cells={1: "南無"}, spans={}) for i in range(60)]
    cs = [sheet.Col(id=1, pos=0, kind="version", title="T1")]
    idx = sheet.scope_rows(rs, cs, "all")
    assert len(idx) == 60 and [idx[i:i + sheet.BATCH_SIZE] for i in range(0, 60, sheet.BATCH_SIZE)][-1] == list(range(50, 60))
