"""連音反向拆解：一段 IAST → 最合理的詞切分（前 3 名），並附套用的規則。

方法：
1. 對每個可能的切點，嘗試 rules.py 的所有反向規則（含「直接相接」），
   得到「前詞＋後詞」的還原形式。
2. 每個還原出的詞交給詞法分析器（morphology.analyzer）檢查是否為合法詞形；
   查不到的詞仍允許（咒語中常有非梵語的音節，如 huru、curu），但大幅扣分。
3. 動態規劃保留每個位置的前 K 名，最後取總分最高的前 3 種切分。
4. 細分（fine）：若某詞在 Monier-Williams 中是複合詞或帶字首（k2 欄位標示，
   如 saṃgata = saṃ + gata），再往下拆成組成部分。

分數只用來排序，不代表學術上的確定性。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from ..morphology.analyzer import UPASARGAS, Analyzer
from .rules import RULES, ZERO, Rule, rules_at

WORD_PENALTY = 0.12  # 每多切一個詞的扣分（避免切得太碎）
UNKNOWN_FACTOR = 0.0  # 字典查不到的詞，信心視為 0
BEAM = 6
# 這些是構詞後綴，不當成複合詞的末段拆開（bhagavat ≠ bhaga + vat）
SUFFIXES = {"vat", "mat", "tva", "tā", "ka", "ya", "in", "vin", "maya", "tara", "tama", "ika"}


@dataclass
class Split:
    text: str  # 輸入的原式
    words: list[str]  # 詞層級的切分（已還原連音）
    rules: list[str]  # 套用的連音規則
    score: float
    surface: list[str] = field(default_factory=list)  # 各詞的表面形式（~ 結尾表示與下一詞連寫）
    fine: list[str] = field(default_factory=list)  # 細分（拆開字首與複合詞成分）
    fine_rules: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)  # 字典查不到的詞

    def to_dict(self) -> dict:
        return {"text": self.text, "split": self.fine or self.words, "words": self.words,
                "rules": self.rules + self.fine_rules, "score": round(self.score, 3),
                "unknown": self.unknown}

    @property
    def spaced(self) -> str:
        """表面形式加上詞間空白：namoratnatrayāya → namo ratnatrayāya。"""
        out = ""
        for piece in self.surface or self.words:
            out += piece[:-1] if piece.endswith("~") else piece + " "
        return out.strip()

    def __str__(self) -> str:
        return " + ".join(self.fine or self.words)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s).strip().lower()


class SandhiSplitter:
    def __init__(self, analyzer: Analyzer, max_word_len: int = 24) -> None:
        self.an = analyzer
        self._junction_notes: list[str] = []
        self.max_word_len = max_word_len

    @lru_cache(maxsize=100_000)
    def word_conf(self, word: str) -> float:
        if not word:
            return 0.0
        best = self.an.best(word)
        return best.confidence if best else UNKNOWN_FACTOR

    def _word_score(self, word: str, total_len: int, surf_len: int | None = None) -> float:
        """詞的分數：信心 × 該詞佔的「表面」字母數（避免還原後變長的詞得到額外加分）。"""
        c = self.word_conf(word)
        if len(word) <= 1 and total_len > 1:
            c *= 0.2  # 單一字母的詞（a、i…）只有在整句就是它時才可信
        elif len(word) == 2 and total_len > 2 and word not in UPASARGAS \
                and word not in self.an.mantra_table:
            c *= 0.6  # 兩個字母的詞多半是誤切
        length = min(len(word), surf_len) if surf_len is not None else len(word)
        return length * c / max(total_len, 1) - WORD_PENALTY

    def split(self, text: str, top: int = 3) -> list[Split]:
        s = _nfc(text).replace(" ", "")
        if not s:
            return []
        n = len(s)
        memo: dict[tuple[int, str], list[tuple[float, tuple[str, ...], tuple[Rule, ...]]]] = {}

        def best(i: int, head: str):
            key = (i, head)
            if key in memo:
                return memo[key]
            cands = []
            # 最後一個詞：吃到結尾
            if i < n or head:
                word = head + s[i:]
                if len(word) <= self.max_word_len + len(head):
                    cands.append((self._word_score(word, n, n - i), (word,), (), (s[i:],)))
            for j in range(i + 1, min(n, i + self.max_word_len)):
                body = s[i:j]
                for rule in rules_at(s, j):
                    if rule is ZERO and j >= n:
                        continue
                    word = head + body + rule.left
                    nxt = j + len(rule.surface)
                    if nxt >= n:  # 規則用掉了結尾，後面已沒有詞可接
                        continue
                    ws = self._word_score(word, n, nxt - i) - rule.cost
                    # 表面形式：母音融合（a + i → e）時兩詞寫在一起，以「~」標記不加空白
                    piece = s[i:nxt] + ("~" if rule.right else "")
                    for sc, words, rules, surf in best(nxt, rule.right):
                        cands.append((ws + sc, (word,) + words, (rule,) + rules, (piece,) + surf))
            cands.sort(key=lambda x: -x[0])
            # 同樣的切分只留一次
            uniq, seen = [], set()
            for c in cands:
                if c[1] not in seen:
                    seen.add(c[1])
                    uniq.append(c)
                if len(uniq) >= BEAM:
                    break
            memo[key] = uniq
            return uniq

        found = list(best(0, ""))
        # 咒語常見的疊用（huru huru、dhuru dhuru）：整段由同一片段重複組成
        for k in (2, 3):
            if n % k == 0 and n // k >= 2 and s[: n // k] * k == s:
                unit = s[: n // k]
                # 疊用本身就是強證據，即使片段不在字典中（多為非梵語的音節）
                sc = 0.5 + 0.5 * self.word_conf(unit)
                found.append((sc, (unit,) * k, (), (unit,) * k))
        found.sort(key=lambda x: -x[0])
        results: list[Split] = []
        seen: set[tuple[str, ...]] = set()
        for sc, words, rules, surf in found:
            if len(results) >= top:
                break
            names = [r.name for r in rules if r is not ZERO]
            if not rules and len(words) > 1 and len(set(words)) == 1:
                names = ["疊用：同一片段重複（咒語常見，如 huru huru）"]
            sp = Split(text=text, words=list(words), surface=list(surf),
                       rules=names,
                       score=sc + WORD_PENALTY,
                       unknown=[w for w in words if self.word_conf(w) == 0])
            sp.fine, sp.fine_rules = self.refine(sp.words)
            key = tuple(sp.fine)
            if key in seen:  # 細分後相同的拆法只留分數最高的
                continue
            seen.add(key)
            results.append(sp)
        return results

    def split_text(self, text: str, top: int = 3) -> list[list[Split]]:
        """以空白分開的每個詞各自拆解。"""
        return [self.split(tok, top) for tok in _nfc(text).split()]

    # ------------------------------------------------------------------
    def refine(self, words: list[str]) -> tuple[list[str], list[str]]:
        """依 MW 的複合詞結構（k2）把詞再拆成字首／前段＋屈折後的末段。"""
        out: list[str] = []
        notes: list[str] = []
        for w in words:
            self._junction_notes = []
            parts = self._expand(w)
            if len(parts) > 1:
                extra = "；".join(self._junction_notes)
                notes.append(f"{w} = {' + '.join(parts)}（依 Monier-Williams 複合詞／字首結構"
                             + (f"；{extra}" if extra else "") + "）")
            out.extend(parts)
        return out, notes

    def _expand(self, word: str, depth: int = 0) -> list[str]:
        if depth > 3 or not self.an.lex:
            return [word]
        for a in self.an.analyze(word):
            if a.pos not in ("名詞", "形容詞", "分詞", "複合詞前段"):
                continue
            stem = a.stem
            for e in self.an.lex.lookup(stem):
                parts = e.parts
                if len(parts) < 2:
                    continue
                front = parts[:-1]
                if parts[-1] in SUFFIXES or len(parts[-1]) < 3:
                    continue
                if not all(len(p) >= 2 and (p in UPASARGAS or self.an.lex.exists(p)) for p in front):
                    continue
                prefix = "".join(front)
                for rule in (ZERO, *RULES):
                    # 前段與末段之間也可能有連音（amṛta + udbhave → amṛtodbhave）
                    if rule.cond or (rule.left and not prefix.endswith(rule.left)):
                        continue
                    surf = prefix[: len(prefix) - len(rule.left)] + rule.surface
                    if not word.startswith(surf):
                        continue
                    rest = rule.right + word[len(surf):]
                    if len(rest) < 2 or not rest.startswith(parts[-1][:1]) or not self.an.is_word(rest):
                        continue
                    if rule is not ZERO:
                        self._junction_notes.append(rule.name)
                    return front + self._expand(rest, depth + 1)
            break  # 只依最佳的名詞性解析細分
        return [word]
