"""Excel 匯出：把報告資料（build_report 的結果）寫成 .xlsx。

工作表：
1. 逐句對照：每句一列；各版本原文、IAST、來源與信心、連音拆解、詞法、注音、天城體、悉曇體、其他候選、依據、Claude 解說、出處。
2. 版本清單：經號、經名、譯者、出處、原文。
3. 說明：推測性質、注音寫法、字型、授權。

悉曇體與天城體欄位指定 Noto Sans Siddham／Noto Sans Devanagari 字型；
電腦沒裝這兩個字型時 Excel 會顯示方框，說明頁有下載方式。
"""

from __future__ import annotations

import io

from mantra.settings import ZHUYIN_STYLES, load as load_settings

HEADER_FILL = "3B2F1E"
ZEBRA_FILL = "F7F4EE"
SOURCE_FILL = {"reference": "D7ECD8", "rule": "E3E8F0", "llm": "FCE8CC", "human": "EADCF3"}


def _words_text(words) -> str:
    out = []
    for w in words:
        if not w.readings:
            out.append(f"{w.word}：字典查不到")
            continue
        a = w.readings[0]
        line = f"{w.word}：{a['stem']}（{a['pos']}" + (f"；{a['grammar']}" if a["grammar"] else "") + "）"
        if a.get("zh"):
            line += f"「{a['zh']}」"
        alts = [f"{b['stem']}（{b['pos']}" + (f"；{b['grammar']}" if b["grammar"] else "") + "）"
                for b in w.readings[1:]]
        if alts:
            line += "；或：" + "、".join(alts)
        out.append(line)
    return "\n".join(out)


def _explanation_text(e: dict | None) -> str:
    if not e:
        return ""
    parts = [("詞分本", e.get("pada_patha")), ("連音", e.get("sandhi_breakdown")),
             ("詞法", e.get("morphology")), ("語義", e.get("meaning")), ("對音", e.get("phonetic_notes"))]
    body = "\n".join(f"【{k}】{v}" for k, v in parts if v)
    return f"（LLM 推測，{e.get('model', '')}）\n{body}" if body else ""


def build_workbook(data: dict):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "逐句對照"
    cjk = "Microsoft JhengHei"
    f_head = Font(name=cjk, bold=True, color="FFFFFF")
    f_cjk = Font(name=cjk, size=11)
    f_small = Font(name=cjk, size=10, color="333333")
    f_iast = Font(name="Calibri", size=12, bold=True, color="1F3A5F")
    f_deva = Font(name="Noto Sans Devanagari", size=13)
    f_sidd = Font(name="Noto Sans Siddham", size=15)
    f_zhuyin = Font(name=cjk, size=11, color="8B261D")
    side = Side(style="thin", color="D6CFC2")
    border = Border(left=side, right=side, top=side, bottom=side)
    top = Alignment(vertical="top", wrap_text=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    version_names = [v["name"] for v in data["versions"]]
    fixed = ["IAST", "來源", "信心", "連音拆解", "詞法", "注音", "天城體", "悉曇體", "其他候選", "依據",
             "Claude 解說", "出處"]
    headers = ["句"] + version_names + fixed
    ws.append(headers)
    for c in ws[1]:
        c.font, c.alignment, c.border = f_head, center, border
        c.fill = PatternFill("solid", start_color=HEADER_FILL)
    ws.row_dimensions[1].height = 26
    col = {h: i + 1 for i, h in enumerate(headers)}
    label = data["source_label"]

    for n, s in enumerate(data["segments"]):
        c = s.chosen
        by_name = {v["name"]: v["text"] for v in s.versions}
        others = "\n".join(f"{o['text']}（{label.get(o['source'], o['source'])} {o['score']:.2f}）" for o in s.others)
        row = [s.index] + [by_name.get(name, "") for name in version_names] + [
            c["text"] if c else "（尚未還原）",
            label.get(c["source"], c["source"]) if c else "",
            round(c["score"], 2) if c else None,
            " + ".join(s.split) if len(s.split) > 1 else "",
            _words_text(s.words),
            s.zhuyin, s.deva, s.siddham, others,
            (c or {}).get("rationale", ""),
            _explanation_text(getattr(s, "explanation", None)),
            s.citation,
        ]
        ws.append(row)
        r = ws.max_row
        lines = 1
        for cell in ws[r]:
            cell.border, cell.alignment, cell.font = border, top, f_small
            if n % 2:
                cell.fill = PatternFill("solid", start_color=ZEBRA_FILL)
            lines = max(lines, str(cell.value or "").count("\n") + 1, len(str(cell.value or "")) // 30 + 1)
        ws.cell(r, 1).alignment = center
        for name in version_names:
            ws.cell(r, col[name]).font = f_cjk
        ws.cell(r, col["IAST"]).font = f_iast
        ws.cell(r, col["注音"]).font = f_zhuyin
        ws.cell(r, col["天城體"]).font = f_deva
        ws.cell(r, col["悉曇體"]).font = f_sidd
        if c:
            ws.cell(r, col["來源"]).fill = PatternFill("solid", start_color=SOURCE_FILL.get(c["source"], "FFFFFF"))
        ws.row_dimensions[r].height = min(max(30, lines * 16), 300)

    widths = {"句": 5, "IAST": 26, "來源": 10, "信心": 7, "連音拆解": 22, "詞法": 42, "注音": 26,
              "天城體": 22, "悉曇體": 22, "其他候選": 30, "依據": 46, "Claude 解說": 46, "出處": 24}
    from openpyxl.utils import get_column_letter

    for h, i in col.items():
        ws.column_dimensions[get_column_letter(i)].width = widths.get(h, 20)
    ws.freeze_panes = ws.cell(2, 2 + len(version_names))
    ws.auto_filter.ref = ws.dimensions

    # 版本清單
    wv = wb.create_sheet("版本清單")
    wv.append(["版本", "經號", "經名", "譯者", "出處", "分句依據", "原文"])
    for c in wv[1]:
        c.font, c.alignment, c.border = f_head, center, border
        c.fill = PatternFill("solid", start_color=HEADER_FILL)
    for v in data["versions"]:
        byline = v["byline"] if v["dynasty"] and v["byline"].startswith(v["dynasty"]) else f"{v['dynasty']} {v['byline']}".strip()
        wv.append([v["id"], v["name"], v["title"], byline, v["citation"], "＊" if v["is_ref"] else "", v["text"]])
        for cell in wv[wv.max_row]:
            cell.font, cell.alignment, cell.border = f_cjk, top, border
    for letter, w in zip("ABCDEFG", (7, 10, 30, 18, 28, 9, 80)):
        wv.column_dimensions[letter].width = w

    # 說明
    st = load_settings()["zhuyin_style"]
    wi = wb.create_sheet("說明")
    rows = [
        ("咒語", data["mantra"]["name"]),
        ("產生時間", data["generated"]),
        ("性質", "IAST 是學術推測：漢字音譯 → 梵語不是一對一的確定轉換。「來源」分四種：已知對照（有梵本出處）、"
                 "規則推測、LLM 推測（Claude 提出）、人工修正。信心只用來排序，不代表正確機率。"),
        ("注音寫法", f"{ZHUYIN_STYLES[st][0]}：{ZHUYIN_STYLES[st][2]}"),
        ("字型", "天城體與悉曇體需安裝 Noto Sans Devanagari、Noto Sans Siddham（Google Fonts 免費下載），否則會顯示方框。"),
        ("全文 IAST", data["full_iast"]),
        ("經文授權", "經文出自 CBETA 中華電子佛典協會，CC BY-NC-SA 3.0 TW；各句出處見「出處」欄。"),
        ("字典授權", "Monier-Williams Sanskrit-English Dictionary (1899)，Cologne Digital Sanskrit Dictionaries，CC BY-NC-SA 3.0。"),
    ]
    for ref in data.get("references", []):
        rows.append((f"已知對照「{ref.name}」", "；".join(ref.sources)))
    wi.append(["項目", "說明"])
    for c in wi[1]:
        c.font, c.border = f_head, border
        c.fill = PatternFill("solid", start_color=HEADER_FILL)
    for k, v in rows:
        wi.append([k, v])
        wi.cell(wi.max_row, 1).font = Font(name=cjk, bold=True)
        wi.cell(wi.max_row, 2).font = f_iast if k == "全文 IAST" else f_cjk
        for cell in wi[wi.max_row]:
            cell.alignment, cell.border = top, border
    wi.column_dimensions["A"].width = 20
    wi.column_dimensions["B"].width = 100
    return wb


def excel_bytes(data: dict) -> bytes:
    buf = io.BytesIO()
    build_workbook(data).save(buf)
    return buf.getvalue()
