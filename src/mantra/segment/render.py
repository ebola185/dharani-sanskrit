"""把對齊表輸出成終端機文字（有顏色）或簡單的 HTML 表格。"""

from __future__ import annotations

import html

import typer

from mantra.segment.aligner import DELETE, DIFF_LABELS, INSERT, SAME, SOUND, SUBST, AlignmentTable, Cell

GAP_MARK = "＿"
_COLORS = {SOUND: typer.colors.YELLOW, SUBST: typer.colors.RED, INSERT: typer.colors.GREEN,
           DELETE: typer.colors.RED}


def cell_terminal(cell: Cell, color: bool = True) -> str:
    out = []
    for u, d in zip(cell.units, cell.diffs):
        if u is None and d == SAME:
            continue  # 參考版本也沒有這個字
        s = GAP_MARK if u is None else u.text
        if color and d != SAME:
            s = typer.style(s, fg=_COLORS[d], bold=d in (SUBST, DELETE))
        out.append(s)
    text = "".join(out) or "—"
    if "order" in cell.flags:
        text += typer.style(" ↕", fg=typer.colors.MAGENTA) if color else " ↕"
    return text


def table_terminal(t: AlignmentTable, color: bool = True) -> str:
    lines = []
    ref = t.names[t.reference]
    lines.append(f"參考版本（分句依據）：{ref}")
    legend = "　".join(
        typer.style(DIFF_LABELS[k], fg=_COLORS[k]) if color else f"{DIFF_LABELS[k]}"
        for k in (SOUND, SUBST, INSERT, DELETE)
    )
    lines.append(f"圖例：{legend}　{GAP_MARK}＝缺字　↕＝順序不同\n")
    for row in t.rows:
        head = f"第 {row.index} 句" + (f"（原文「{row.label}」）" if row.label else "")
        lines.append(head)
        for name, cell in zip(t.names, row.cells):
            mark = "＊" if name == ref else "　"
            lines.append(f"  {mark}{name:<8} {cell_terminal(cell, color)}")
        lines.append("")
    return "\n".join(lines)


_CSS = """
body{font-family:'Microsoft JhengHei','Noto Sans TC',sans-serif;margin:2em;color:#222}
table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:.3em .6em;vertical-align:top}
th{background:#f4f1ea}.ref{background:#fbf8f1}
.sound{background:#fff1b8}.subst{background:#ffc9c9;font-weight:bold}.insert{background:#c9f2c9}
.delete{color:#c00}.order{outline:2px dashed #a0a}.legend span{padding:0 .4em;margin-right:.5em}
small{color:#666}
"""


def table_html(t: AlignmentTable, title: str = "", citations: list[str] | None = None) -> str:
    esc = html.escape
    head = "".join(
        f"<th{' class=ref' if i == t.reference else ''}>{esc(n)}"
        + (f"<br><small>{esc(citations[i])}</small>" if citations else "") + "</th>"
        for i, n in enumerate(t.names)
    )
    body = []
    for row in t.rows:
        tds = []
        for i, cell in enumerate(row.cells):
            parts = []
            for u, d in zip(cell.units, cell.diffs):
                if u is None and d == SAME:
                    continue  # 參考版本也沒有這個字
                s = GAP_MARK if u is None else esc(u.text)
                parts.append(s if d == SAME else f"<span class={d} title='{DIFF_LABELS[d]}'>{s}</span>")
            cls = " ".join(c for c in ("ref" if i == t.reference else "", "order" if cell.flags else "") if c)
            tds.append(f"<td class='{cls}'>{''.join(parts) or '—'}</td>")
        label = f"<br><small>原文「{esc(row.label)}」</small>" if row.label else ""
        body.append(f"<tr><th>第 {row.index} 句{label}</th>{''.join(tds)}</tr>")
    legend = "".join(f"<span class={k}>{DIFF_LABELS[k]}</span>" for k in (SOUND, SUBST, INSERT, DELETE))
    return f"""<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><title>{esc(title)}</title>
<style>{_CSS}</style><h1>{esc(title)}</h1>
<p class=legend>圖例：{legend} {GAP_MARK}＝缺字　虛線框＝順序不同　淡底色欄＝參考版本（分句依據）</p>
<table><tr><th></th>{head}</tr>{''.join(body)}</table>
<p><small>經文來源：CBETA 中華電子佛典協會（CC BY-NC-SA 3.0 TW）。換字（音近）依《廣韻》音類判斷。</small></p></html>"""
