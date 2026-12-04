"""一句咒語的完整還原：已知對照 → 規則法候選 → （可選）LLM 補充，合併排序。"""

from __future__ import annotations

from dataclasses import dataclass, field

from mantra.segment.splitter import Unit

from .candidates import Candidate, Reconstructor, default_reconstructor, rule_only_reconstructor
from .reference import ReferenceMatcher, default_matcher

LLM_THRESHOLD = 0.6  # 規則法最高分低於此值時才（在允許的情況下）詢問 LLM


@dataclass
class SegmentResult:
    hanzi: str
    text: str  # 含夾注
    notes: list[str]
    candidates: list[Candidate] = field(default_factory=list)
    llm_used: bool = False

    def to_dict(self) -> dict:
        return {"hanzi": self.hanzi, "notes": self.notes,
                "iast_candidates": [c.to_dict() for c in self.candidates]}


def reconstruct_units(units: list[Unit], parallels: list[str] | None = None, *, top: int = 5,
                      use_llm: bool = False, use_reference: bool = True, reconstructor: Reconstructor | None = None,
                      matcher: ReferenceMatcher | None = None) -> SegmentResult:
    rc = reconstructor or (default_reconstructor() if use_reference else rule_only_reconstructor())
    mt = matcher or default_matcher()
    hanzi = "".join(u.char for u in units)
    res = SegmentResult(hanzi, "".join(u.text for u in units), [n for u in units for n in u.notes])
    cands: list[Candidate] = []
    for c in (mt.match(hanzi) if use_reference else []):
        _attach_split(rc, c)
        cands.append(c)
    rule = rc.candidates(units, top=top)
    cands.extend(rule)
    best_rule = max((c.score for c in rule), default=0.0)
    if use_llm and best_rule < LLM_THRESHOLD and not any(c.source == "reference" for c in cands):
        from . import llm

        if llm.available():
            extra = llm.suggest(res.text, parallels or [], rule)
            for c in extra:
                _attach_split(rc, c)
            cands.extend(extra)
            res.llm_used = True
    # 同一個 IAST 只留分數最高的來源
    merged: dict[str, Candidate] = {}
    for c in sorted(cands, key=lambda c: -c.score):
        key = c.text.replace(" ", "")
        if key not in merged:
            merged[key] = c
    res.candidates = list(merged.values())[:top]
    return res


def _attach_split(rc: Reconstructor, c: Candidate) -> None:
    if rc.splitter is None or c.split:
        return
    _, splits = rc.lex_score(c.text)
    if splits:
        if c.source == "reference" and "取自「" in c.rationale:
            # 從參考句逐字對應取出的一段沒有詞界，補上空白；完整參考句維持原文寫法
            c.text = " ".join(sp.spaced for sp in splits)
        c.split = [w for sp in splits for w in (sp.fine or sp.words)]
        c.split_rules = [r for sp in splits for r in sp.rules + sp.fine_rules]
        c.unknown = [w for sp in splits for w in sp.unknown]
