"""命令列介面。Phase 0 只有骨架，各指令會在後續 Phase 逐步實作。"""

from __future__ import annotations

import typer

from mantra import __version__

app = typer.Typer(help="佛經咒語研究工具", no_args_is_help=True, add_completion=False)


def _todo(phase: str) -> None:
    typer.echo(f"此指令尚未實作（預定在 {phase} 完成）。")
    raise typer.Exit(code=1)


@app.command()
def version() -> None:
    """顯示版本。"""
    typer.echo(f"mantra-tool {__version__}")


@app.command("check-cbeta")
def check_cbeta() -> None:
    """測試這台電腦能否連到 CBETA API 與 GitHub 上的 CBETA XML。"""
    import httpx

    from mantra.cbeta import endpoints as ep

    checks = [
        ("CBETA API 搜尋", ep.SEARCH, {"q": "揭帝揭帝", "rows": 1}),
        ("CBETA API 經目", ep.WORKS, {"work": "T0251"}),
        ("GitHub CBETA XML", f"{ep.XML_P5_RAW}/T/T08/T08n0251.xml", None),
    ]
    ok_all = True
    with httpx.Client(headers={"User-Agent": ep.USER_AGENT}, timeout=20) as client:
        for name, url, params in checks:
            try:
                r = client.get(url, params=params)
                ok = r.status_code == 200
                detail = f"HTTP {r.status_code}"
            except httpx.HTTPError as e:
                ok, detail = False, type(e).__name__
            ok_all &= ok
            typer.echo(f"{'✓' if ok else '✗'} {name}：{detail}")
    raise typer.Exit(code=0 if ok_all else 1)


@app.command()
def search(keyword: str) -> None:
    """在 CBETA 搜尋關鍵字。"""
    _todo("Phase 1")


@app.command()
def fetch(work: str, juan: int = typer.Option(1, "--juan", help="卷數")) -> None:
    """抓取指定經號的某一卷原文。"""
    _todo("Phase 1")


@app.command()
def transliterate(
    text: str,
    to: str = typer.Option("zhuyin,deva,siddham", "--to", help="目標文字，以逗號分隔"),
) -> None:
    """把 IAST 轉寫成注音、天城體、悉曇體。"""
    _todo("Phase 2")


@app.command("find-variants")
def find_variants(query: str) -> None:
    """找出同一咒語的各個版本。"""
    _todo("Phase 3")


@app.command()
def align(mantra_id: int) -> None:
    """分句並跨版本對齊。"""
    _todo("Phase 3")


@app.command()
def reconstruct(mantra_id: int) -> None:
    """還原 IAST、拆解連音、詞法分析。"""
    _todo("Phase 5")


@app.command()
def report(mantra_id: int, output: str = typer.Option("report.html", "-o", "--output")) -> None:
    """產生 HTML 報告。"""
    _todo("Phase 6")


@app.command()
def edit(segment_id: int, iast: str = typer.Option(..., "--iast")) -> None:
    """人工修正某一句的 IAST。"""
    _todo("Phase 6")


if __name__ == "__main__":
    app()
