"""連音（sandhi）反向規則表。

每條規則描述「表面形式 surface」在兩詞交界處，可能是由
「前詞結尾 left」＋「後詞開頭 right」連音而成。拆解時反過來套用。

例：surface="e", left="a", right="i" 表示 a + i → e（如 mahā + indra → mahendra）。
"""

from __future__ import annotations

from dataclasses import dataclass

VOWELS = "aāiīuūṛṝḷeo"
SHORT_LONG = {"a": "aā", "i": "iī", "u": "uū"}
VOICED_CONS = set("gjḍdbṅñṇnmyrlvh")  # 有聲子音（含 h 與半元音、鼻音）
VOICED_START = ("g", "gh", "j", "jh", "ḍ", "ḍh", "d", "dh", "b", "bh", "ṅ", "ñ", "ṇ", "n", "m",
                "y", "r", "l", "v", "h")


def is_vowel(ch: str) -> bool:
    return bool(ch) and ch[0] in VOWELS


def is_voiced(ch: str) -> bool:
    """後一個音是否有聲（母音或有聲子音）。"""
    return bool(ch) and (ch[0] in VOWELS or ch[0] in VOICED_CONS)


@dataclass(frozen=True)
class Rule:
    surface: str  # 表面上看到的字母
    left: str  # 還原後前詞的結尾
    right: str  # 還原後後詞的開頭（會接在後詞表面字母之前）
    name: str  # 規則說明（中文）
    cond: str = ""  # 後接條件：vowel / voiced / nonvowel_a / 指定字母（以 | 分隔）
    cost: float = 0.03  # 套用一次規則的扣分（越不常見越高）

    def applies(self, following: str) -> bool:
        c = self.cond
        if not c:
            return True
        if c == "end":
            return following == ""
        if not following:
            return False
        if c == "vowel":
            return is_vowel(following)
        if c == "voiced":
            return is_voiced(following)
        if c == "voiced_cons":
            return following[0] in VOICED_CONS
        if c == "vowel_not_a":
            return is_vowel(following) and following[0] != "a"
        if c == "cons":
            return not is_vowel(following)
        return any(following.startswith(x) for x in c.split("|"))


def _vowel_rules() -> list[Rule]:
    rules: list[Rule] = []
    # 同類母音合併：a/ā + a/ā → ā，i/ī + i/ī → ī，u/ū + u/ū → ū
    for short, pair in SHORT_LONG.items():
        long_ = pair[1]
        for l in pair:
            for r in pair:
                rules.append(Rule(long_, l, r, f"{l} + {r} → {long_}（同類母音合併）"))
    # guṇa：a/ā + i/ī → e，a/ā + u/ū → o，a/ā + ṛ → ar
    for l in "aā":
        for r in "iī":
            rules.append(Rule("e", l, r, f"{l} + {r} → e（guṇa）"))
        for r in "uū":
            rules.append(Rule("o", l, r, f"{l} + {r} → o（guṇa）"))
        rules.append(Rule("ar", l, "ṛ", f"{l} + ṛ → ar（guṇa）"))
        # vṛddhi：a/ā + e/ai → ai，a/ā + o/au → au
        rules.append(Rule("ai", l, "e", f"{l} + e → ai（vṛddhi）"))
        rules.append(Rule("ai", l, "ai", f"{l} + ai → ai（vṛddhi）"))
        rules.append(Rule("au", l, "o", f"{l} + o → au（vṛddhi）"))
        rules.append(Rule("au", l, "au", f"{l} + au → au（vṛddhi）"))
    # 半元音化：i/ī + 異類母音 → y，u/ū + 異類母音 → v，ṛ + 母音 → r
    for l in "iī":
        rules.append(Rule("y", l, "", f"{l} + 母音 → y + 母音（半元音化）", cond="vowel"))
    for l in "uū":
        rules.append(Rule("v", l, "", f"{l} + 母音 → v + 母音（半元音化）", cond="vowel"))
    rules.append(Rule("r", "ṛ", "", "ṛ + 母音 → r + 母音（半元音化）", cond="vowel", cost=0.06))
    # e/o/ai/au + 母音
    rules.append(Rule("ay", "e", "", "e + 母音 → ay + 母音", cond="vowel", cost=0.05))
    rules.append(Rule("av", "o", "", "o + 母音 → av + 母音", cond="vowel", cost=0.05))
    rules.append(Rule("āy", "ai", "", "ai + 母音 → āy + 母音", cond="vowel", cost=0.05))
    rules.append(Rule("āv", "au", "", "au + 母音 → āv + 母音", cond="vowel", cost=0.05))
    rules.append(Rule("a", "e", "", "e + 母音 → a + 母音（y 脫落）", cond="vowel_not_a", cost=0.08))
    rules.append(Rule("ā", "ai", "", "ai + 母音 → ā + 母音（y 脫落）", cond="vowel", cost=0.08))
    # e/o + a → e'/o'（avagraha，a 脫落）
    rules.append(Rule("e'", "e", "a", "e + a → e'（a 脫落，avagraha）", cost=0.02))
    rules.append(Rule("o'", "aḥ", "a", "-aḥ + a → o'（a 脫落，avagraha）", cost=0.02))
    rules.append(Rule("e", "e", "a", "e + a → e（a 脫落，未寫 avagraha）", cost=0.08))
    rules.append(Rule("o", "aḥ", "a", "-aḥ + a → o（a 脫落，未寫 avagraha）", cost=0.08))
    return rules


def _visarga_rules() -> list[Rule]:
    return [
        Rule("o", "aḥ", "", "-aḥ + 有聲子音 → -o", cond="voiced_cons"),
        Rule("a", "aḥ", "", "-aḥ + 非 a 母音 → -a（visarga 脫落）", cond="vowel_not_a", cost=0.06),
        Rule("ā", "āḥ", "", "-āḥ + 有聲音 → -ā（visarga 脫落）", cond="voiced", cost=0.06),
        Rule("r", "ḥ", "", "-iḥ/-uḥ 等 + 有聲音 → -r", cond="voiced", cost=0.05),
        Rule("ś", "ḥ", "", "-ḥ + c/ch/ś → -ś", cond="c|ś"),
        Rule("ṣ", "ḥ", "", "-ḥ + ṭ/ṭh/ṣ → -ṣ（複合詞中亦見於 k/p 前）", cond="ṭ|ṣ|k|p"),
        Rule("s", "ḥ", "", "-ḥ + t/th/s → -s", cond="t|s"),
    ]


def _consonant_rules() -> list[Rule]:
    rules = [
        Rule("d", "t", "", "-t + 有聲音 → -d", cond="voiced"),
        Rule("g", "k", "", "-k + 有聲音 → -g", cond="voiced"),
        Rule("ḍ", "ṭ", "", "-ṭ + 有聲音 → -ḍ", cond="voiced"),
        Rule("b", "p", "", "-p + 有聲音 → -b", cond="voiced"),
        Rule("n", "t", "", "-t + 鼻音 → -n", cond="n|m"),
        Rule("ṅ", "k", "", "-k + 鼻音 → -ṅ", cond="n|m"),
        Rule("c", "t", "", "-t + c/ch → -c", cond="c"),
        Rule("j", "t", "", "-t + j/jh → -j", cond="j"),
        Rule("l", "t", "", "-t + l → -l", cond="l"),
        Rule("l", "n", "", "-n + l → -l̐", cond="l", cost=0.06),
        Rule("cch", "t", "ś", "-t + ś → -cch"),
        Rule("ddh", "t", "h", "-t + h → -ddh", cost=0.05),
        Rule("ṃ", "m", "", "-m + 子音 → -ṃ", cond="cons", cost=0.01),
        Rule("ṅ", "m", "", "-m + 喉音 → -ṅ（鼻音同化）", cond="k|g", cost=0.02),
        Rule("ñ", "m", "", "-m + 顎音 → -ñ（鼻音同化）", cond="c|j", cost=0.02),
        Rule("ṇ", "m", "", "-m + 捲舌音 → -ṇ（鼻音同化）", cond="ṭ|ḍ", cost=0.02),
        Rule("n", "m", "", "-m + 齒音 → -n（鼻音同化）", cond="t|d", cost=0.02),
        Rule("ṃś", "n", "", "-n + ś → -ṃś", cond="", cost=0.05),
        Rule("ṃs", "n", "", "-n + t → -ṃst", cond="t", cost=0.05),
        Rule("nn", "n", "", "-n（短母音後）+ 母音 → -nn", cond="vowel", cost=0.04),
        Rule("ñ", "n", "", "-n + c/j/ś → -ñ", cond="c|j|ś", cost=0.04),
    ]
    return rules


RULES: list[Rule] = _vowel_rules() + _visarga_rules() + _consonant_rules()
ZERO = Rule("", "", "", "直接相接（無連音變化）", cost=0.0)


def rules_at(text: str, pos: int) -> list[Rule]:
    """在 text 的 pos 位置可以套用的規則（含「直接相接」）。"""
    out = [ZERO]
    for r in RULES:
        end = pos + len(r.surface)
        if text.startswith(r.surface, pos) and r.applies(text[end:]):
            out.append(r)
    return out
