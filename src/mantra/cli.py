"""命令列介面。Phase 0 只有骨架，各指令會在後續 Phase 逐步實作。"""

from __future__ import annotations

import sys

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


def _client(offline: bool = False, refresh: bool = False):
    from mantra.cbeta.client import CbetaClient
    from mantra.cbeta.http import CachedHttp

    return CbetaClient(CachedHttp(offline=offline, refresh=refresh))


def _fail(e: Exception) -> None:
    typer.echo(f"✗ {e}", err=True)
    typer.echo(
        "提示：若是連不到 CBETA，請確認網路，或改在可以連上 cbdata.dila.edu.tw 的電腦上執行。",
        err=True,
    )
    raise typer.Exit(code=2)


@app.command()
def search(
    keyword: str,
    rows: int = typer.Option(10, "--rows", help="最多列出幾筆（每筆會再查一次上下文）"),
    start: int = typer.Option(0, "--start", help="從第幾筆開始（翻頁用）"),
    no_context: bool = typer.Option(False, "--no-context", help="不查行號與上下文（較快）"),
    offline: bool = typer.Option(False, "--offline", help="只用本機快取"),
) -> None:
    """在 CBETA 搜尋（自動忽略夾注，例如「麼抳鉢訥銘」可命中「麼抳鉢訥銘(二合)」）。"""
    from mantra.cbeta.http import FetchError

    client = _client(offline=offline)
    try:
        total, hits = client.search(keyword, rows=rows, start=start, contexts=not no_context)
    except FetchError as e:
        _fail(e)
    for line in client.log[:1]:
        typer.echo(line)
    typer.echo(f"「{keyword}」共 {total} 筆（顯示第 {start + 1}–{start + len(hits)} 筆）\n")
    for i, h in enumerate(hits, start + 1):
        typer.echo(f"{i}. {h.work} 卷{h.juan}《{h.title}》 {h.byline}（{h.dynasty or '朝代不詳'}）")
        for lb, ctx in h.contexts:
            typer.echo(f"     {h.vol} p.{lb}  {ctx}")
    if total > start + len(hits):
        typer.echo(f"\n還有更多結果，可加 --start {start + len(hits)} 看下一頁。")


@app.command()
def fetch(
    work: str,
    juan: int = typer.Option(1, "--juan", help="卷數"),
    source: str = typer.Option("auto", "--source", help="auto／api／xml"),
    vol: str = typer.Option(None, "--vol", help="冊別，例如 T20（只有用 XML 且查不到冊別時需要）"),
    dharani: bool = typer.Option(False, "--dharani", help="只顯示咒語段落"),
    json_out: str = typer.Option(None, "--json", help="另存完整結構化資料（JSON）"),
    refresh: bool = typer.Option(False, "--refresh", help="忽略快取，重新下載"),
    offline: bool = typer.Option(False, "--offline", help="只用本機快取"),
) -> None:
    """抓取指定經號的某一卷，保留夾注（括號內小字）、缺字與行號。"""
    import json
    from pathlib import Path

    from mantra.cbeta.http import FetchError

    client = _client(offline=offline, refresh=refresh)
    try:
        j = client.fetch(work, juan, source=source, vol=vol)
    except (FetchError, ValueError) as e:
        _fail(e)
    for line in client.log:
        typer.echo(line)
    typer.echo(f"《{j.title}》第 {j.juan} 卷　{j.byline}　{j.citation()}\n")

    paras = j.dharanis() if dharani else j.paragraphs
    if dharani and not paras:
        typer.echo("這一卷沒有標記為咒語（dharani）的段落。")
    refs: list[str] = []
    for p in paras:
        mark = "【咒】" if p.kind == "dharani" else ""
        typer.echo(f"{p.start_lb} {mark}{p.text(noterefs=dharani)}")
        if dharani:
            typer.echo(f"        出處：{j.citation(p.start_lb, p.end_lb)}\n")
            refs += [t.code for t in p.tokens if t.kind == "noteref"]
    if dharani and refs:
        typer.echo("校勘註：")
        for n in refs:
            if n in j.footnotes:
                typer.echo(f"  [{n}] {j.footnotes[n]}")
    if json_out:
        Path(json_out).write_text(json.dumps(j.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        typer.echo(f"\n已存成 {json_out}")
    typer.echo("\n經文來源：CBETA 中華電子佛典協會（CC BY-NC-SA 3.0 TW）")


@app.command()
def transliterate(
    text: str,
    to: str = typer.Option(
        "syllables,zhuyin,deva,siddham", "--to",
        help="目標，以逗號分隔：iast、syllables（音節）、zhuyin（注音）、deva（天城體）、siddham（悉曇體）",
    ),
) -> None:
    """把 IAST 轉寫成注音、天城體、悉曇體。"""
    from mantra.script import TARGETS, transliterate as tr
    from mantra.script.zhuyin import ZhuyinError

    try:
        result = tr(text, to.split(","))
    except (ValueError, ZhuyinError) as e:
        typer.echo(f"✗ {e}", err=True)
        raise typer.Exit(code=2)
    width = max(len(TARGETS[k][0]) for k in result)
    for key, value in result.items():
        label = TARGETS[key][0]
        typer.echo(f"{label}{'　' * (width - len(label))}：{value}")
    if "siddham" in result:
        typer.echo("（悉曇體需要 Noto Sans Siddham 字型才能正確顯示；終端機看不到時，Phase 6 的 HTML 報告會內嵌字型。）")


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


def main() -> None:
    # Windows 終端機預設不是 UTF-8，先切換，避免罕用字變成亂碼或報錯
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    app()


if __name__ == "__main__":
    main()
