"""命令列介面（mantra 指令）。"""

from __future__ import annotations

import sys

import typer

from mantra import __version__

app = typer.Typer(help="佛經咒語研究工具", no_args_is_help=True, add_completion=False)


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


def _parse_selection(text: str, n: int) -> list[int]:
    text = text.strip().lower()
    if text in ("all", "a", "全部"):
        return list(range(1, n + 1))
    out = set()
    for part in text.replace("，", ",").split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return sorted(i for i in out if 1 <= i <= n)


@app.command("find-variants")
def find_variants(
    query: str = typer.Argument(..., help="咒語名稱（如 大悲咒）、咒文、或位置（如 T0251:0848c21、T1050:4:0062c24）"),
    threshold: float = typer.Option(0.5, "--threshold", help="相似度門檻（0–1）"),
    max_fetch: int = typer.Option(40, "--max-fetch", help="最多檢查幾卷"),
    rows: int = typer.Option(20, "--rows", help="每個片段最多取幾筆檢索結果"),
    select: str = typer.Option(None, "--select", help="直接指定要納入的編號，如 1,2,5 或 all（不互動）"),
    yes: bool = typer.Option(False, "--yes", "-y", help="全部納入，不互動"),
    name: str = typer.Option(None, "--name", help="存檔用的咒語名稱"),
    offline: bool = typer.Option(False, "--offline", help="只用本機快取"),
) -> None:
    """找出同一咒語在各經典的版本，勾選後存進資料庫。"""
    from mantra.cbeta.http import FetchError
    from mantra.db import DB
    from mantra.variants.finder import VariantFinder, resolve_seed

    client = _client(offline=offline)
    try:
        seed = resolve_seed(query, client)
    except (FetchError, ValueError) as e:
        _fail(e)
    typer.echo(f"基準版本：{seed.source}\n  {seed.raw}\n")
    finder = VariantFinder(client, rows=rows, max_fetch=max_fetch, threshold=threshold,
                           progress=lambda m: typer.echo(f"  … {m}", err=True))
    cands = finder.find(seed)
    for line in finder.log:
        typer.echo(f"  ! {line}", err=True)
    if not cands:
        typer.echo("沒有找到相似度超過門檻的版本。")
        raise typer.Exit(code=1)
    typer.echo(f"\n找到 {len(cands)} 個候選版本（依相似度排序）：\n")
    for i, c in enumerate(cands, 1):
        tag = "【基準】" if c.is_seed else ""
        typer.echo(f"{i:>3}. {tag}{c.work} 卷{c.juan}《{c.title}》{c.byline}（{c.dynasty or '朝代不詳'}）"
                   f"  相似度 {c.score:.2f}")
        typer.echo(f"      {c.citation}")
        typer.echo(f"      {c.raw[:80]}{'…' if len(c.raw) > 80 else ''}")
    if yes:
        chosen = list(range(1, len(cands) + 1))
    elif select:
        chosen = _parse_selection(select, len(cands))
    else:
        typer.echo("")
        ans = typer.prompt("要納入比較的編號（例：1,2,5 或 1-4 或 all）", default="all")
        chosen = _parse_selection(ans, len(cands))
    if not chosen:
        typer.echo("沒有選任何版本，未存檔。")
        raise typer.Exit(code=1)
    db = DB()
    mid = db.add_mantra(name or seed.name, [query] if query != seed.name else [], query)
    for i, c in enumerate(cands, 1):
        db.upsert_work(c.work, c.title, c.byline, c.dynasty, c.vol)
        vid = db.add_version(mid, work=c.work, juan=c.juan, lb_start=c.lb_start, lb_end=c.lb_end,
                             citation=c.citation, units=c.units, score=c.score,
                             found_by="；".join(sorted(c.found_by)), selected=i in chosen)
        db.conn.execute("UPDATE versions SET text=? WHERE id=?", (c.raw, vid))
    db.conn.commit()
    typer.echo(f"\n已存成咒語 #{mid}，納入 {len(chosen)} 個版本。下一步：mantra align {mid}")


@app.command("mantras")
def list_mantras() -> None:
    """列出資料庫中的咒語與版本。"""
    from mantra.db import DB

    db = DB()
    rows = db.mantras()
    if not rows:
        typer.echo("資料庫中還沒有咒語，請先執行 mantra find-variants。")
    for m in rows:
        typer.echo(f"#{m['id']} {m['name']}")
        for v in db.versions(m["id"], selected_only=False):
            mark = "✓" if v["selected"] else "　"
            split_mark = "（手動分句）" if v["manual_splits"] else ""
            typer.echo(f"   {mark} 版本 {v['id']}：{v['work']} {v['citation']}{split_mark}  {v['text'][:50]}")


@app.command("rename")
def rename_mantra(mantra_id: int, name: str = typer.Argument(..., help="新的名稱，例：往生咒")) -> None:
    """修改咒語的名稱（報告標題會用這個名稱）。"""
    from mantra.db import DB

    db = DB()
    if db.mantra(mantra_id) is None:
        typer.echo(f"✗ 找不到咒語 #{mantra_id}", err=True)
        raise typer.Exit(code=2)
    db.conn.execute("UPDATE mantras SET name=? WHERE id=?", (name, mantra_id))
    db.conn.commit()
    typer.echo(f"✓ 咒語 #{mantra_id} 改名為「{name}」")


@app.command("pick")
def pick(mantra_id: int, versions: str = typer.Argument(..., help="要納入的版本編號，如 3,4,7 或 all")) -> None:
    """重新選擇要納入比較的版本（版本編號見 mantra mantras）。"""
    from mantra.db import DB

    db = DB()
    allv = db.versions(mantra_id, selected_only=False)
    ids = {v["id"] for v in allv}
    if versions.strip().lower() == "all":
        keep = ids
    else:
        keep = {int(x) for x in versions.replace("，", ",").split(",") if x.strip()}
    if not keep <= ids:
        typer.echo(f"✗ 版本編號 {sorted(keep - ids)} 不屬於咒語 #{mantra_id}", err=True)
        raise typer.Exit(code=2)
    for v in allv:
        db.set_selected(v["id"], v["id"] in keep)
    db.log_edit("mantras", mantra_id, "selected_versions", None, ",".join(map(str, sorted(keep))))
    typer.echo(f"咒語 #{mantra_id} 現在納入 {len(keep)} 個版本。")


def _version_segments(db, v, max_len: int):
    from mantra.segment.splitter import segments_from_raw

    return segments_from_raw(v["text"], db.units(v), v["manual_splits"], max_len=max_len)


@app.command()
def align(
    mantra_id: int,
    reference: int = typer.Option(None, "--reference", help="以哪個版本的分句為準（版本編號）"),
    html_out: str = typer.Option(None, "--html", help="另存成 HTML 對照表"),
    max_len: int = typer.Option(8, "--max-len", help="沒有句數或標點時，每句最多幾字"),
    no_color: bool = typer.Option(False, "--no-color", help="不使用顏色"),
) -> None:
    """分句並跨版本對齊，列出逐句對照表。"""
    from pathlib import Path

    from mantra.db import DB
    from mantra.segment.aligner import build_table
    from mantra.segment.render import table_html, table_terminal

    db = DB()
    m = db.mantra(mantra_id)
    if m is None:
        typer.echo(f"✗ 找不到咒語 #{mantra_id}", err=True)
        raise typer.Exit(code=2)
    vs = db.versions(mantra_id)
    if not vs:
        typer.echo("✗ 這個咒語沒有納入任何版本", err=True)
        raise typer.Exit(code=2)
    segs = [_version_segments(db, v, max_len) for v in vs]
    names = [v["work"] if [x["work"] for x in vs].count(v["work"]) == 1 else f"{v['work']}#{v['id']}" for v in vs]
    ref_idx = None
    if reference is not None:
        ids = [v["id"] for v in vs]
        if reference not in ids:
            typer.echo(f"✗ 版本 {reference} 不在納入的版本中", err=True)
            raise typer.Exit(code=2)
        ref_idx = ids.index(reference)
    if ref_idx is None:
        # 預設以搜尋時的基準版本為準
        ref_idx = next((k for k, v in enumerate(vs) if "種子" in (v["found_by"] or "")), None)
    table = build_table(names, segs, reference=ref_idx)
    # 存分句結果與對齊後所屬的列
    for k, v in enumerate(vs):
        db.replace_segments(v["id"], segs[k])
    typer.echo(f"咒語 #{mantra_id} {m['name']}：{len(vs)} 個版本，{len(table.rows)} 句\n")
    for k, v in enumerate(vs):
        basis = {"number": "原文句數", "punct": "標點", "structure": "結構詞", "length": "字數",
                 "manual": "手動", "whole": "未分句"}.get(segs[k][0].basis if segs[k] else "", "")
        typer.echo(f"  版本 {v['id']} {names[k]}：{len(segs[k])} 句（分句依據：{basis}）  {v['citation']}")
    typer.echo("")
    typer.echo(table_terminal(table, color=not no_color))
    if html_out:
        Path(html_out).write_text(
            table_html(table, f"{m['name']} 版本對照", [v["citation"] for v in vs]), encoding="utf-8")
        typer.echo(f"已存成 {html_out}")


@app.command()
def resplit(
    version_id: int,
    spec: str = typer.Argument(None, help="用 | 標出切點，如「揭帝|揭帝|般羅揭帝|般羅僧揭帝|菩提|莎婆訶」"),
    clear: bool = typer.Option(False, "--clear", help="清除手動分句，恢復自動分句"),
) -> None:
    """手動調整某個版本的分句，結果存進資料庫（修改紀錄另存）。"""
    from mantra.db import DB
    from mantra.segment.splitter import resplit as do_resplit, segments_from_raw, units_of

    db = DB()
    v = db.version(version_id)
    if v is None:
        typer.echo(f"✗ 找不到版本 {version_id}", err=True)
        raise typer.Exit(code=2)
    if clear:
        db.set_manual_splits(version_id, None, "清除手動分句")
        typer.echo("已恢復自動分句。")
        return
    if not spec:
        segs = segments_from_raw(v["text"], db.units(v), v["manual_splits"])
        typer.echo("目前分句：" + "|".join(s.hanzi for s in segs))
        typer.echo("要修改時：mantra resplit " + str(version_id) + " \"" + "|".join(s.hanzi for s in segs) + "\"")
        return
    base = segments_from_raw(v["text"], db.units(v))
    try:
        do_resplit(units_of(base), spec)
    except ValueError as e:
        typer.echo(f"✗ {e}", err=True)
        raise typer.Exit(code=2)
    db.set_manual_splits(version_id, spec.replace("｜", "|"), "手動分句")
    typer.echo(f"已存檔。執行 mantra align {v['mantra_id']} 查看新的對照表。")


@app.command("setup-lexicon")
def setup_lexicon(
    source: str = typer.Option("", "--from", help="已下載的 mw.txt 路徑（省略則自動從 GitHub 下載，約 50 MB）"),
) -> None:
    """下載 Monier-Williams 梵英字典並建成本機 SQLite（詞法分析與連音拆解需要）。"""
    from pathlib import Path

    from mantra.morphology.lexicon import MW_CITATION, MW_DB, MW_TXT, MW_URL, build_lexicon, download_mw

    txt = Path(source) if source else MW_TXT
    if not txt.exists():
        typer.echo(f"下載 Monier-Williams 字典：{MW_URL}\n（約 50 MB，請稍候…）")
        try:
            download_mw(txt)
        except OSError as e:
            typer.echo(f"✗ 下載失敗：{e}\n可以用瀏覽器開上面的網址存成 mw.txt，再執行 mantra setup-lexicon --from mw.txt", err=True)
            raise typer.Exit(code=1)
    typer.echo(f"建立字典資料庫：{MW_DB}（約 10–60 秒）")
    n = build_lexicon(txt, MW_DB)
    typer.echo(f"✓ 完成，共 {n:,} 筆詞條。\n出處：{MW_CITATION}")


def _analyzer():
    from mantra.morphology.analyzer import Analyzer
    from mantra.morphology.lexicon import MW_DB, Lexicon

    if not MW_DB.exists():
        typer.echo("⚠ 尚未安裝字典，只能查咒語用語表。請先執行：mantra setup-lexicon", err=True)
        return Analyzer(None)
    return Analyzer(Lexicon(MW_DB))


@app.command()
def analyze(
    words: list[str] = typer.Argument(..., help="一個或多個 IAST 詞，如 gate bodhi svāhā"),
    top: int = typer.Option(5, "--top", help="每個詞最多列出幾種解析"),
) -> None:
    """詞法分析：詞幹、詞性、格／數／性或動詞形式、字義（列出所有可能）。"""
    an = _analyzer()
    for w in words:
        results = an.analyze(w)
        typer.echo(f"■ {w}")
        if not results:
            typer.echo("  （字典中找不到，可能是非梵語的咒語音節或拼法不同）")
        for i, a in enumerate(results[:top], 1):
            typer.echo(f"  {i}. {a.stem}［{a.pos}］{a.grammar}　信心 {a.confidence:.2f}（來源：{a.source}）")
            if a.zh:
                typer.echo(f"     中文：{a.zh}")
            if a.en:
                typer.echo(f"     英文：{a.en}")
            if a.note:
                typer.echo(f"     說明：{a.note}")
        if len(results) > top:
            typer.echo(f"  …另有 {len(results) - top} 種解析（用 --top 顯示更多）")


@app.command()
def sandhi(
    text: str = typer.Argument(..., help="IAST，如 pārasaṃgate 或 namoratnatrayāya"),
    top: int = typer.Option(3, "--top", help="列出前幾名的拆法"),
    whole: bool = typer.Option(False, "--whole", help="把空白也去掉，整段一起拆"),
) -> None:
    """拆解連音（sandhi），列出最合理的前幾種切分與套用的規則。"""
    from mantra.sandhi.splitter import SandhiSplitter

    sp = SandhiSplitter(_analyzer())
    tokens = [text] if whole else text.split()
    for tok in tokens:
        typer.echo(f"■ {tok}")
        for i, r in enumerate(sp.split(tok, top), 1):
            typer.echo(f"  {i}. {' + '.join(r.fine or r.words)}　（分數 {min(r.score, 1):.2f}）")
            for rule in r.rules + r.fine_rules:
                typer.echo(f"     規則：{rule}")
            if r.unknown:
                typer.echo(f"     字典查不到：{', '.join(r.unknown)}")


SOURCE_LABEL = {"rule": "規則", "reference": "已知對照", "llm": "LLM 推測", "human": "人工"}


def _word_analyses(words: list[str]) -> list[dict]:
    from mantra.morphology.analyzer import default_analyzer

    an = default_analyzer()
    out = []
    for w in words:
        a = an.best(w)
        if a is None:
            out.append({"word": w, "stem": "", "pos": "（字典查不到）", "grammar": "", "meaning": ""})
        else:
            out.append({"word": w, "stem": a.stem, "pos": a.pos, "grammar": a.grammar,
                        "meaning": a.zh or a.en[:80]})
    return out


def _print_result(label: str, res, show: int, verbose: bool) -> None:
    typer.echo(f"■ {label}　{res.text}")
    if not res.candidates:
        typer.echo("    （沒有候選）")
    for i, c in enumerate(res.candidates[:show], 1):
        typer.echo(f"  {i}. {c.text}　信心 {c.score:.2f}（{SOURCE_LABEL.get(c.source, c.source)}）")
        if c.split and len(c.split) > 1:
            typer.echo(f"     連音拆解：{' + '.join(c.split)}")
        if verbose or i == 1:
            typer.echo(f"     依據：{c.rationale}")
        if verbose and c.syllables:
            for hz, syl, basis in c.syllables:
                typer.echo(f"       {hz} → {syl}：{basis}")
    if res.candidates and res.candidates[0].split:
        typer.echo("     第 1 名的詞法：")
        for a in _word_analyses(res.candidates[0].split):
            if a["stem"]:
                typer.echo(f"     · {a['word']}：{a['stem']}［{a['pos']}］{a['grammar']}"
                           + (f"　{a['meaning']}" if a["meaning"] else ""))
    typer.echo("")


@app.command()
def reconstruct(
    mantra_id: int = typer.Argument(None, help="咒語編號（mantra mantras 可查）；用 --text 時可省略"),
    text: str = typer.Option(None, "--text", help="直接還原一段漢字，例：\"唵麼抳鉢訥銘(二合)吽\"，可用 | 分句"),
    top: int = typer.Option(3, "--top", help="每句列出幾個候選"),
    use_llm: bool = typer.Option(False, "--llm", help="規則法分數過低時請 Claude 補充（需要 ANTHROPIC_API_KEY，結果標為 LLM 推測）"),
    reference: int = typer.Option(None, "--reference", help="以哪個版本的分句為準（版本編號）"),
    no_known: bool = typer.Option(False, "--rules-only", help="不用已知對照（data/reference），只看規則法的結果"),
    verbose: bool = typer.Option(False, "-v", "--verbose", help="列出每個字的音節依據"),
    max_len: int = typer.Option(8, "--max-len", help="沒有句數或標點時，每句最多幾字"),
) -> None:
    """漢字音譯 → 梵語 IAST 候選（附信心與依據），並做連音拆解與詞法分析。"""
    from mantra.morphology.lexicon import MW_DB
    from mantra.reconstruct.pipeline import reconstruct_units

    if not MW_DB.exists():
        typer.echo("⚠ 尚未安裝字典，候選只依語音排序。建議先執行：mantra setup-lexicon", err=True)
    if use_llm:
        from mantra.reconstruct import llm

        if not llm.available():
            typer.echo("⚠ 沒有設定 ANTHROPIC_API_KEY 或未安裝 anthropic 套件，略過 LLM。", err=True)
    typer.echo("提醒：以下都是推測，請對照依據判斷；信心分數只用來排序。\n")

    if text:
        from mantra.segment.splitter import parse_text, resplit, split

        if "|" in text:
            spec = "|".join("".join(u.char for u in parse_text(part).units) for part in text.split("|"))
            segs = resplit(_units_of(text), spec)
        else:
            segs = split(text, max_len=max_len)
        for s in segs:
            res = reconstruct_units(s.units, top=top, use_llm=use_llm, use_reference=not no_known)
            _print_result(f"第 {s.index} 句", res, top, verbose)
        return
    if mantra_id is None:
        typer.echo("✗ 請給咒語編號，或用 --text 直接輸入漢字", err=True)
        raise typer.Exit(code=2)

    from mantra.db import DB
    from mantra.segment.aligner import build_table

    db = DB()
    m = db.mantra(mantra_id)
    vs = db.versions(mantra_id) if m else []
    if not vs:
        typer.echo(f"✗ 找不到咒語 #{mantra_id} 或沒有納入版本", err=True)
        raise typer.Exit(code=2)
    segs = [_version_segments(db, v, max_len) for v in vs]
    names = [v["work"] for v in vs]
    ids = [v["id"] for v in vs]
    ref_idx = ids.index(reference) if reference in ids else next(
        (k for k, v in enumerate(vs) if "種子" in (v["found_by"] or "")), None)
    table = build_table(names, segs, reference=ref_idx)
    ref_idx = table.reference
    seg_ids = db.replace_segments(ids[ref_idx], segs[ref_idx])
    for k, v in enumerate(vs):
        if k != ref_idx:
            db.replace_segments(v["id"], segs[k])
    typer.echo(f"咒語 #{mantra_id} {m['name']}：以版本 {ids[ref_idx]} {names[ref_idx]} 的分句為準，"
               f"共 {len(table.rows)} 句；其他版本當作對照。\n")
    llm_count = 0
    for k, row in enumerate(table.rows):
        ref_cell = row.cells[ref_idx]
        units = [u for u in ref_cell.units if u is not None]
        if not units:
            continue
        parallels = [f"{names[j]}：{c.text}" for j, c in enumerate(row.cells) if j != ref_idx and c.text]
        res = reconstruct_units(units, parallels, top=max(top, 5), use_llm=use_llm, use_reference=not no_known)
        llm_count += res.llm_used
        seg_idx = segs[ref_idx][k].index if k < len(segs[ref_idx]) else k + 1
        seg_id = seg_ids[k] if k < len(seg_ids) else None
        analyses = _word_analyses(res.candidates[0].split) if res.candidates and res.candidates[0].split else []
        db.save_reconstructions(seg_id, ids[ref_idx], seg_idx, res.hanzi, res.candidates, analyses)
        _print_result(f"第 {seg_idx} 句（句子編號 {seg_id}）", res, top, verbose)
        if parallels:
            typer.echo("     對照：" + "；".join(parallels) + "\n")
    typer.echo(f"已存進資料庫（每句前 5 個候選）。" + (f"其中 {llm_count} 句用了 LLM。" if llm_count else ""))


def _units_of(text: str):
    from mantra.segment.splitter import parse_text

    return parse_text(text.replace("|", "")).units


@app.command()
def report(
    mantra_id: int,
    output: str = typer.Option(None, "-o", "--output", help="輸出檔名（預設：咒語名稱.html）"),
    reference: int = typer.Option(None, "--reference", help="以哪個版本的分句為準（版本編號）"),
    no_embed: bool = typer.Option(False, "--no-embed-fonts", help="不內嵌字型，改連 Google Fonts（檔案較小，但需要網路）"),
    max_len: int = typer.Option(8, "--max-len", help="沒有句數或標點時，每句最多幾字"),
) -> None:
    """產生完整的 HTML 報告（版本對照、IAST、連音、詞法、注音、天城體、悉曇體、出處）。"""
    import re
    from pathlib import Path

    from mantra.db import DB
    from mantra.report.html import write_report

    db = DB()
    m = db.mantra(mantra_id)
    if m is None:
        typer.echo(f"✗ 找不到咒語 #{mantra_id}", err=True)
        raise typer.Exit(code=2)
    out = Path(output) if output else Path(re.sub(r'[\\/:*?"<>|]', "_", m["name"])[:40] + ".html")
    try:
        write_report(db, mantra_id, out, embed_fonts=not no_embed, reference=reference, max_len=max_len)
    except ValueError as e:
        typer.echo(f"✗ {e}", err=True)
        raise typer.Exit(code=2)
    typer.echo(f"✓ 報告已存成 {out.resolve()}\n  用瀏覽器開啟即可（字型已內嵌，離線也能顯示悉曇體）。")


@app.command()
def edit(
    segment_id: int = typer.Argument(..., help="句子編號（報告中每句下方有，或用 --list 查）"),
    iast: str = typer.Option(None, "--iast", help="修正後的 IAST，詞間用空白，例：\"pāragate\""),
    note: str = typer.Option("", "--note", help="修正理由或出處（會顯示在報告的「依據」）"),
    undo: bool = typer.Option(False, "--undo", help="撤銷這句最近一次的人工修正"),
) -> None:
    """人工修正某一句的 IAST。修正另存一筆，原本的推測不會被覆蓋；可用 --undo 撤銷。"""
    import unicodedata

    from mantra.db import DB

    db = DB()
    seg = db.segment(segment_id)
    if seg is None:
        typer.echo(f"✗ 找不到句子 {segment_id}（重新執行 align／reconstruct 後編號可能改變，請看最新的報告）", err=True)
        raise typer.Exit(code=2)
    rows = [r for r in db.reconstructions(seg["version_id"], seg["idx"]) if r["hanzi"] == seg["hanzi"]]
    current = rows[0]["iast"] if rows else ""
    typer.echo(f"句子 {segment_id}：{seg['text']}")
    if undo:
        human = [r for r in rows if r["source"] == "human"]
        if not human:
            typer.echo("這句沒有人工修正可以撤銷。")
            raise typer.Exit(code=1)
        db.delete_reconstruction(human[0]["id"])
        db.log_edit("segment", segment_id, "iast", human[0]["iast"], None, "撤銷")
        rest = [r for r in rows if r["id"] != human[0]["id"]]
        typer.echo(f"已撤銷「{human[0]['iast']}」，現在採用：{rest[0]['iast'] if rest else '（無）'}")
        return
    if iast is None:
        for r in rows[:6]:
            typer.echo(f"  {r['iast']}　{SOURCE_LABEL.get(r['source'], r['source'])}　信心 {r['score']:.2f}")
        typer.echo('用 --iast "…" 修正，例：mantra edit %d --iast "%s" --note "依某某梵本"' % (segment_id, current or "…"))
        return
    new = unicodedata.normalize("NFC", " ".join(iast.split()))
    if new.isascii() and any(c in new for c in "AIURMHzSTDN"):
        typer.echo("⚠ 看起來像 ASCII 轉寫（Harvard-Kyoto 等）。本工具以 IAST 為準，請用含變音符號的寫法，例：pāragate。", err=True)
    db.add_human_reconstruction(segment_id, seg["version_id"], seg["idx"], seg["hanzi"], new, note)
    db.log_edit("segment", segment_id, "iast", current, new, note)
    typer.echo(f"✓ 已存：{current or '（無）'} → {new}（人工修正，原本的推測仍保留）")
    from mantra.script import to_devanagari

    typer.echo(f"  天城體：{to_devanagari(new)}")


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
