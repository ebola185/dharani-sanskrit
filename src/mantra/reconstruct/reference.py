"""已知對照（data/reference/*.yaml）：有可靠梵本或學界公認還原的咒語，優先採用並標示出處。"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from mantra.paths import REFERENCE_DIR

from .candidates import Candidate


@dataclass
class RefLine:
    hanzi: str
    iast: str
    syllables: list[tuple[str, str]] = field(default_factory=list)
    note: str = ""


@dataclass
class Reference:
    key: str
    name: str
    sources: list[str]
    work: str
    lines: list[RefLine]
    path: str = ""

    @property
    def citation(self) -> str:
        return "；".join(self.sources)


def load_references(ref_dir: Path | None = None) -> list[Reference]:
    d = ref_dir or REFERENCE_DIR
    out = []
    for p in sorted(Path(d).glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if not data.get("sources"):
            continue  # 沒有出處的對照不採用
        lines = []
        for ln in data.get("lines", []):
            syl = []
            for pair in str(ln.get("syllables", "")).split():
                if "=" in pair:
                    h, s = pair.split("=", 1)
                    syl.append((h, "" if s == "-" else s))
            lines.append(RefLine(ln["hanzi"], ln["iast"], syl, ln.get("note", "")))
        out.append(Reference(data.get("key", p.stem), data.get("name", p.stem), data["sources"],
                             data.get("work", ""), lines, str(p)))
    return out


def learned_syllables(refs: list[Reference]) -> dict[str, list[tuple[str, str]]]:
    """參考對照中的逐字對應：漢字 → [(音節, 依據)]。"""
    table: dict[str, list[tuple[str, str]]] = {}
    for r in refs:
        for ln in r.lines:
            for h, s in ln.syllables:
                if not s:
                    continue
                basis = f"參考對照 {r.name}（{r.work} {ln.hanzi} → {ln.iast}；{r.sources[0][:40]}…）"
                if all(x[0] != s for x in table.get(h, [])):
                    table.setdefault(h, []).append((s, basis))
    return table


class ReferenceMatcher:
    def __init__(self, refs: list[Reference] | None = None, phonology=None) -> None:
        self.refs = load_references() if refs is None else refs
        self.ph = phonology

    def match(self, hanzi: str, min_sim: float = 0.7, max_lines: int = 3) -> list[Candidate]:
        """找出與這句漢字最相近的參考句（可連續 1–3 句，或一句中的一段）。"""
        from mantra.segment.aligner import locate, pair_similarity

        chars = list(hanzi)
        found: list[tuple[float, Reference, str, str, str]] = []
        for r in self.refs:
            for i in range(len(r.lines)):
                for k in range(1, max_lines + 1):
                    group = r.lines[i: i + k]
                    if len(group) < k:
                        break
                    ref_hz = "".join(g.hanzi for g in group)
                    sim = pair_similarity(chars, list(ref_hz), self.ph)
                    notes = "；".join(g.note for g in group if g.note)
                    if sim >= min_sim:
                        found.append((sim, r, " ".join(g.iast for g in group), ref_hz, notes))
                    if k == 1 and group[0].syllables and len(chars) < len(ref_hz):
                        # 本句只是參考句的一部分：用逐字對應取出那一段
                        ln = group[0]
                        sim2, a, b = locate(chars, [h for h, _ in ln.syllables], self.ph)
                        if sim2 >= min_sim:
                            part = "".join(syl for _, syl in ln.syllables[a: b + 1])
                            sub = "".join(h for h, _ in ln.syllables[a: b + 1])
                            found.append((sim2 * 0.97, r, part, f"{sub}（取自「{ln.hanzi}」）", ln.note))
        found.sort(key=lambda x: -x[0])
        out, seen = [], set()
        for sim, r, text, ref_hz, notes in found:
            if text.replace(" ", "") in seen:
                continue
            seen.add(text.replace(" ", ""))
            why = (f"已知對照：{r.name}（{r.work}「{ref_hz}」，與本句中古音相似度 {sim:.2f}）。"
                   f"出處：{r.citation}" + (f"。註：{notes}" if notes else ""))
            # 相似度不到 1 時分數下降得很快，避免把別句的對照排在前面
            out.append(Candidate(text, round(0.98 * sim ** 4, 3), "reference", why, phon=sim, lex=1.0))
        return out[:2]


@lru_cache(maxsize=1)
def default_matcher() -> ReferenceMatcher:
    return ReferenceMatcher()
