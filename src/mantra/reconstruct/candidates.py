"""一句漢字音譯 → 多個 IAST 候選（規則法）。

步驟：
1. 每個音節位置取得音節候選（phonetic.py：悉曇字記＋中古音規則＋夾注）。
2. 咒語套語（唵、莎訶、怛姪他、南無…）整段對照 config/mantra_words.yaml。
3. 依語音權重做集束搜尋（beam search），得到數百個音節串。
4. 每個音節串用連音拆解＋Monier-Williams 字典打分：能拆成真實的詞，分數就高。
5. 總分 = 0.4 × 語音分數 + 0.6 × 字典分數，取前幾名。

每個候選附上逐音節的依據，報告中可以展開查看。
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from mantra.paths import CONFIG_DIR
from mantra.segment.splitter import Unit

from .phonetic import CharOptions, PhoneticModel, Syl, default_model

PHON_WEIGHT = 0.4
LEX_WEIGHT = 0.6
BEAM = 400
RESCORE = 300


@dataclass
class Candidate:
    text: str  # IAST（詞間加空白）
    score: float
    source: str  # rule / reference / llm / human
    rationale: str  # 總結說明
    phon: float = 0.0  # 語音分數
    lex: float = 0.0  # 字典分數
    syllables: list[tuple[str, str, str]] = field(default_factory=list)  # (漢字, 音節, 依據)
    split: list[str] = field(default_factory=list)  # 連音拆解（細分）
    split_rules: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"text": self.text, "score": round(self.score, 3), "source": self.source,
                "rationale": self.rationale, "phon": round(self.phon, 3), "lex": round(self.lex, 3),
                "syllables": self.syllables, "split": self.split, "split_rules": self.split_rules,
                "unknown": self.unknown}


def _load_phrases(path: Path) -> dict[str, list[tuple[str, float, str]]]:
    """漢字套語 → [(IAST, 權重, 依據)]。"""
    out: dict[str, list[tuple[str, float, str]]] = {}
    if not path.exists():
        return out
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for key, info in data.items():
        forms = [key]
        if key == "namaḥ":
            forms = ["namo", "namaḥ", "nama"]
        for h in info.get("hanzi", []) or []:
            for k, f in enumerate(forms):
                out.setdefault(h, []).append((f, 1.0 - 0.1 * k, f"咒語套語對照：{h} → {f}（config/mantra_words.yaml）"))
    return out


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


class Reconstructor:
    def __init__(self, splitter=None, model: PhoneticModel | None = None,
                 phrases: Path = CONFIG_DIR / "mantra_words.yaml") -> None:
        self.model = model or default_model()
        self.splitter = splitter
        self.phrases = _load_phrases(phrases)

    # ------------------------------------------------------------------
    def _phrase_spans(self, groups: list[CharOptions]) -> dict[int, list[tuple[int, list]]]:
        """在音節位置序列中找出套語：起點 → [(終點(不含), 候選)]。"""
        spans: dict[int, list[tuple[int, list]]] = {}
        hanzi = [g.hanzi for g in groups]
        for i in range(len(groups)):
            acc = ""
            for j in range(i, min(len(groups), i + 6)):
                acc += hanzi[j]
                if acc in self.phrases:
                    spans.setdefault(i, []).append((j + 1, self.phrases[acc]))
        return spans

    def syllable_strings(self, units: list[Unit], beam: int = BEAM):
        """集束搜尋：回傳 [(音節串, 語音分數, [(漢字, 音節, 依據)])]。"""
        groups = self.model.options(units)
        spans = self._phrase_spans(groups)
        n = len(groups)
        # 狀態：位置 → [(log 權重和, 音節數, 字串, 依據)]
        states: dict[int, list[tuple[float, int, str, tuple]]] = {0: [(0.0, 0, "", ())]}
        for i in range(n):
            cur = states.get(i, [])
            if not cur:
                continue
            cur.sort(key=lambda x: -(x[0] / max(x[1], 1)))
            cur = cur[:beam]
            for lw, cnt, text, trail in cur:
                for s in groups[i].options:
                    t = self._join(text, s)
                    states.setdefault(i + 1, []).append(
                        (lw + math.log(max(s.weight, 1e-4)), cnt + 1, t,
                         trail + ((groups[i].hanzi, s.text, s.basis),)))
                for end, opts in spans.get(i, []):
                    hz = "".join(g.hanzi for g in groups[i:end])
                    for iast, w, basis in opts:
                        # 套語算成 (end - i) 個位置，權重高
                        k = end - i
                        states.setdefault(end, []).append(
                            (lw + k * math.log(w), cnt + k, (text + " " + iast).strip() + " ",
                             trail + ((hz, iast, basis),)))
        final = states.get(n, [])
        out, seen = [], set()
        for lw, cnt, text, trail in sorted(final, key=lambda x: -(x[0] / max(x[1], 1))):
            key = text.replace(" ", "")
            if key in seen:
                continue
            seen.add(key)
            out.append((text.strip(), math.exp(lw / max(cnt, 1)), list(trail)))
            if len(out) >= beam:
                break
        return out

    @staticmethod
    def _join(text: str, s: Syl) -> str:
        # 入聲尾與下一字聲母相同時只寫一次（怛 tat + 他 tha → tattha 不自然，取 tatha 亦列為候選由字典判斷）
        if text and s.onset and text[-1] == s.onset[0] and text[-1] not in "aāiīuūeo ":
            return text[:-1] + s.text
        return text + s.text

    # ------------------------------------------------------------------
    def lex_score(self, text: str):
        """字典分數 0–1 與最佳拆法。沒有字典時回傳 0。"""
        if self.splitter is None:
            return 0.0, None
        parts = [p for p in text.split() if p]
        total_len = sum(len(p) for p in parts) or 1
        score, splits = 0.0, []
        for p in parts:
            sp = self._split(p)
            if sp is None:
                continue
            splits.append(sp)
            score += max(0.0, min(sp.score, 1.0)) * len(p)
        return score / total_len, splits

    @lru_cache(maxsize=50_000)
    def _split(self, text: str):
        res = self.splitter.split(text, top=1)
        return res[0] if res else None

    def candidates(self, units: list[Unit], top: int = 5) -> list[Candidate]:
        strings = self.syllable_strings(units)
        if not strings:
            return []
        rescored = []
        for text, phon, trail in strings[:RESCORE]:
            lex, splits = self.lex_score(text)
            score = PHON_WEIGHT * phon + LEX_WEIGHT * lex if self.splitter else phon
            rescored.append((score, phon, lex, text, trail, splits))
        rescored.sort(key=lambda x: -x[0])
        out: list[Candidate] = []
        seen: set[str] = set()
        for score, phon, lex, text, trail, splits in rescored:
            if splits:
                spaced = " ".join(sp.spaced for sp in splits)
                fine = [w for sp in splits for w in (sp.fine or sp.words)]
                rules = [r for sp in splits for r in sp.rules + sp.fine_rules]
                unknown = [w for sp in splits for w in sp.unknown]
            else:
                spaced, fine, rules, unknown = text, [], [], []
            if spaced in seen:
                continue
            seen.add(spaced)
            why = f"語音 {phon:.2f}" + (f"、字典 {lex:.2f}" if self.splitter else "（未安裝字典，只依語音）")
            if unknown:
                why += f"；字典查不到：{', '.join(unknown)}"
            out.append(Candidate(_nfc(spaced), round(score, 3), "rule", why, phon, lex,
                                 [tuple(t) for t in trail], fine, rules, unknown))
            if len(out) >= top:
                break
        return out


@lru_cache(maxsize=1)
def default_reconstructor() -> Reconstructor:
    from mantra.morphology.analyzer import default_analyzer
    from mantra.sandhi.splitter import SandhiSplitter

    an = default_analyzer()
    return Reconstructor(SandhiSplitter(an) if an.lex else None)


@lru_cache(maxsize=1)
def rule_only_reconstructor() -> Reconstructor:
    """不使用已知對照（也不用其逐字對應）的純規則法，用來檢驗規則本身的效果。"""
    from mantra.morphology.analyzer import default_analyzer
    from mantra.sandhi.splitter import SandhiSplitter

    an = default_analyzer()
    return Reconstructor(SandhiSplitter(an) if an.lex else None, model=PhoneticModel())
