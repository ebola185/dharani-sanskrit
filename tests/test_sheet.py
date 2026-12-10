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
    x = server.get(f"/m/{mid}/sheet.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert server.get(f"/m/{mid}/classic").status_code == 200
    # 不是 Excel 的檔案要給清楚的錯誤
    r = server.post("/import", data={"data": "data:text/plain;base64,aGVsbG8=", "name": "x", "filename": "x.txt"})
    assert httpx.URL(r.headers["location"]).params["kind"] == "error"
