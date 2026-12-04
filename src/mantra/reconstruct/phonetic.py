"""漢字（含夾注）→ 梵語音節候選。

每個候選都附「依據」，分兩種來源：

1. 悉曇字記（data/phonology/siddham_ziji.tsv）：智廣《悉曇字記》(T2132) 為每個悉曇字母
   指定的漢字，例如 迦 → ka/ga、伽 → gha、婆 → ba/bha。這是唐代音譯的直接證據，權重最高。
2. 中古音規則：由《廣韻》音韻地位推出。聲母 → 梵語子音（端 → t、定 → d/dh…），
   韻 → 母音，陽聲韻尾 → -ṃ/-n/-m，入聲韻尾 → -t/-r/-k/-p…（也可能不發音）。
   規則表在本檔下方，每條都有註解，可依研究需要調整權重。

夾注的作用：
- 引：本字母音拉長（a → ā）。
- 二合／三合：與前一（二）字合成一個音節，前面的字只取子音（薩嚩二合 → sva）。
- 半音：只取子音（或韻尾）。
- 重：送氣或濁送氣（伽重 → gha）；輕：不送氣。
- 反切（如「寧也反」）：用反切上字的聲母、下字的韻母取代本字讀音。

所有權重只是相對的偏好，用來排序，不代表確定性。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from mantra.paths import PHONOLOGY_DIR
from mantra.segment.splitter import Unit
from mantra.variants.normalize import MCReading, Phonology, default_phonology, parse_position

# ---------------------------------------------------------------------------
# 中古音 → 梵語 規則表（權重 0–1）
# ---------------------------------------------------------------------------

# 聲母 → 子音候選。全濁聲母（並定羣澄從）在唐代音譯中常對應梵語濁音與濁送氣音。
INITIALS: dict[str, list[tuple[str, float]]] = {
    "幫": [("p", 1.0), ("b", 0.3)],
    "滂": [("ph", 1.0), ("p", 0.4)],
    "並": [("b", 1.0), ("bh", 0.8), ("v", 0.6)],  # 婆 ba/bha；縛 va
    # 唐代（尤其不空以後）的密教音譯，次濁聲母帶有同部位的濁塞音（明 mb、泥 nd、疑 ŋg），
    # 所以常用來譯梵語的 b、d、g（如 訥 → d、麼 → ba）
    "明": [("m", 1.0), ("b", 0.5), ("v", 0.2)],
    "端": [("t", 1.0), ("ṭ", 0.3)],
    "透": [("th", 1.0), ("t", 0.4), ("ṭh", 0.3)],
    "定": [("d", 1.0), ("dh", 0.8), ("ḍ", 0.3)],
    "泥": [("n", 1.0), ("d", 0.5), ("ṇ", 0.3)],
    "知": [("ṭ", 1.0), ("t", 0.6), ("c", 0.2)],  # 知組對應捲舌音
    "徹": [("ṭh", 1.0), ("th", 0.5), ("ṭ", 0.3)],
    "澄": [("ḍ", 0.9), ("ḍh", 0.7), ("d", 0.7), ("dh", 0.5), ("j", 0.3)],
    "孃": [("ṇ", 1.0), ("n", 0.7), ("ḍ", 0.3), ("ñ", 0.3)],
    "精": [("c", 1.0), ("s", 0.2)],
    "清": [("ch", 1.0), ("c", 0.4)],
    "從": [("j", 1.0), ("jh", 0.5)],
    "心": [("s", 1.0), ("ś", 0.4)],
    "邪": [("s", 0.6), ("j", 0.6)],
    "莊": [("c", 1.0)],
    "初": [("ch", 1.0), ("kṣ", 0.5)],  # 叉 kṣa
    "崇": [("j", 1.0)],
    "生": [("ṣ", 1.0), ("s", 0.7), ("ś", 0.5)],
    "俟": [("ṣ", 0.7), ("j", 0.4)],
    "章": [("c", 1.0)],
    "昌": [("ch", 1.0), ("c", 0.3)],
    "船": [("j", 1.0)],
    "書": [("ś", 1.0), ("ṣ", 0.5)],
    "常": [("j", 0.8), ("ś", 0.6), ("d", 0.3)],
    "日": [("ñ", 1.0), ("j", 0.6), ("n", 0.3)],  # 若 ña / jña
    "見": [("k", 1.0), ("g", 0.4)],
    "溪": [("kh", 1.0), ("k", 0.5)],
    "羣": [("g", 1.0), ("gh", 0.8), ("k", 0.2)],
    "疑": [("g", 0.8), ("ṅ", 0.7), ("", 0.2)],
    "曉": [("h", 1.0)],
    "匣": [("h", 0.8), ("g", 0.4), ("v", 0.3)],
    "影": [("", 1.0)],  # 零聲母：以母音起首
    "云": [("v", 0.7), ("", 0.5), ("h", 0.2)],
    "以": [("y", 1.0), ("", 0.3)],
    "來": [("r", 1.0), ("l", 0.9)],
}

# 韻 → 主要母音候選（短音；長音另外產生）
_A = [("a", 1.0)]
VOWELS: dict[str, list[tuple[str, float]]] = {
    **dict.fromkeys("歌戈", _A), "麻": [("a", 1.0), ("e", 0.3)],
    **dict.fromkeys("支脂之微", [("i", 1.0), ("e", 0.3)]),
    **dict.fromkeys("齊祭", [("e", 1.0), ("i", 0.6)]), "廢": [("e", 0.8), ("a", 0.4)],
    "魚": [("o", 0.8), ("u", 0.6)], "虞": [("u", 1.0), ("o", 0.6)], "模": [("u", 1.0), ("o", 0.9)],
    **dict.fromkeys("尤侯幽", [("u", 1.0), ("o", 0.7)]),
    **dict.fromkeys("豪肴", [("o", 0.9), ("au", 0.6)]), **dict.fromkeys("宵蕭", [("o", 0.6), ("e", 0.4), ("au", 0.4)]),
    **dict.fromkeys("佳皆夬灰咍", [("ai", 0.7), ("e", 0.7), ("a", 0.3)]), "泰": [("ai", 0.7), ("a", 0.5), ("e", 0.5)],
    **dict.fromkeys("東冬鍾", [("u", 1.0), ("o", 0.8)]), "江": [("a", 0.8), ("o", 0.5)],
    **dict.fromkeys("陽唐", _A), "庚": [("a", 0.9), ("e", 0.5)], "耕": [("e", 0.7), ("a", 0.6)],
    **dict.fromkeys("清青", [("e", 0.9), ("i", 0.7)]), "蒸": [("i", 1.0), ("e", 0.4)],
    "登": [("a", 0.8), ("e", 0.6)],  # 僧 saṃ
    **dict.fromkeys("真臻殷", [("i", 1.0), ("e", 0.3)]), **dict.fromkeys("諄文", [("u", 1.0), ("o", 0.4)]),
    "元": [("a", 0.9), ("e", 0.5)], "魂": [("u", 0.9), ("o", 0.7)], "痕": [("a", 0.6), ("e", 0.6)],
    **dict.fromkeys("寒桓刪山", _A), **dict.fromkeys("先仙", [("a", 0.8), ("e", 0.7), ("i", 0.3)]),
    "侵": [("i", 1.0), ("a", 0.3)], **dict.fromkeys("覃談咸銜嚴凡", [("a", 1.0), ("o", 0.2)]),
    **dict.fromkeys("鹽添", [("e", 0.8), ("a", 0.6)]),
}

# 韻 → 韻尾
CODAS: dict[str, str] = {}
for _r in "東冬鍾江陽唐庚耕清青蒸登":
    CODAS[_r] = "ng"
for _r in "真臻諄文殷元魂痕寒桓刪山先仙":
    CODAS[_r] = "n"
for _r in "侵覃談咸銜鹽添嚴凡":
    CODAS[_r] = "m"

# 韻尾 → 梵語音節尾（"" 表示韻尾在音譯中不發音）
CODA_OPTIONS: dict[str, list[tuple[str, float]]] = {
    "": [("", 1.0)],
    "ng": [("ṃ", 0.8), ("", 0.6), ("ṅ", 0.3)],
    "n": [("", 0.7), ("n", 0.6), ("ṃ", 0.5), ("ṇ", 0.3)],
    "m": [("ṃ", 0.8), ("m", 0.5), ("", 0.5)],
    # 入聲：-t 在唐代音譯常對應 -r/-l/-s（薩 sar-/sat-、達 dhar-）
    "k": [("", 0.9), ("k", 0.6), ("g", 0.3)],
    "t": [("", 0.9), ("t", 0.5), ("r", 0.5), ("d", 0.4), ("s", 0.3), ("l", 0.2)],
    "p": [("", 0.9), ("p", 0.6), ("b", 0.3)],
}
_ENTERING = {"ng": "k", "n": "t", "m": "p"}

ASPIRATE = {"k": "kh", "g": "gh", "c": "ch", "j": "jh", "ṭ": "ṭh", "ḍ": "ḍh", "t": "th", "d": "dh",
            "p": "ph", "b": "bh"}
DEASPIRATE = {v: k for k, v in ASPIRATE.items()}
LONG = {"a": "ā", "i": "ī", "u": "ū", "ṛ": "ṝ"}
SHORT = {v: k for k, v in LONG.items()}
NASAL_CODAS = ("ṃ", "n", "m", "ṇ", "ṅ")


@dataclass(frozen=True)
class Syl:
    """一個音節候選：子音＋母音＋音節尾。"""

    onset: str
    vowel: str
    coda: str
    weight: float
    basis: str  # 依據（中文）

    @property
    def text(self) -> str:
        return self.onset + self.vowel + self.coda


@dataclass
class CharOptions:
    """一個漢字（或二合後的一組字）的音節候選。"""

    hanzi: str
    notes: list[str]
    options: list[Syl] = field(default_factory=list)


def _load_ziji(path: Path) -> dict[str, list[tuple[str, str, str]]]:
    table: dict[str, list[tuple[str, str, str]]] = {}
    if not path.exists():
        return table
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        ch, iast, lb, desc = line.split("\t")
        table.setdefault(ch, []).append((iast, lb, desc))
    return table


def _split_syllable(s: str) -> tuple[str, str, str]:
    m = re.match(r"^([^aāiīuūṛṝḷeo]*)([aāiīuūṛṝḷ]|ai|au|e|o)(.*)$", s)
    if not m:
        return s, "", ""
    onset, vowel, coda = m.groups()
    if vowel == "a" and coda[:1] in ("i", "u"):
        vowel, coda = "a" + coda[0], coda[1:]
    return onset, vowel, coda


class PhoneticModel:
    def __init__(self, phonology: Phonology | None = None, ziji: Path | None = None,
                 learned: dict[str, list[tuple[str, str]]] | None = None) -> None:
        self.ph = phonology or default_phonology()
        self.ziji = _load_ziji(ziji or PHONOLOGY_DIR / "siddham_ziji.tsv")
        # 已知對照中的逐字對應（reference.learned_syllables）
        self.learned = learned or {}

    # ------------------------------------------------------------------
    def readings_for(self, unit: Unit) -> list[tuple[MCReading, float, str]]:
        """本字的中古音讀法；有反切夾注時以反切為準。"""
        for n in unit.notes:
            m = re.fullmatch(r"(\S)(\S)[反切]", n.strip())
            if m:
                up, low = self.ph.readings(m.group(1)), self.ph.readings(m.group(2))
                if up and low:
                    x, y = up[0], low[0]
                    pos = f"{x.initial}{'合' if y.rounded else '開'}{y.division}{y.rhyme}{y.tone}"
                    return [(parse_position(pos), 1.0, f"反切「{n}」：{x.initial}母＋{y.rhyme}韻")]
        out = []
        for i, r in enumerate(self.ph.readings(unit.char)):
            via = f"（經由「{r.via}」）" if r.via else ""
            out.append((r, 1.0, f"《廣韻》{r.position}{via}"))  # 多音字各讀法同等看待
        return out

    @lru_cache(maxsize=20_000)
    def _char_syllables(self, ch: str, notes: tuple[str, ...]) -> tuple[Syl, ...]:
        unit = Unit(ch, list(notes))
        out: dict[str, Syl] = {}

        def add(s: Syl) -> None:
            if s.text not in out or out[s.text].weight < s.weight:
                out[s.text] = s

        for iast, lb, desc in self.ziji.get(ch, []):
            on, vo, co = _split_syllable(iast)
            add(Syl(on, vo, co, 1.0, f"《悉曇字記》{lb}：{desc}"))
        for iast, basis in self.learned.get(ch, []):
            on, vo, co = _split_syllable(iast)
            add(Syl(on, vo, co, 0.9 if vo else 0.5, basis))  # 只有子音的對應（訥=d）多半只在二合中成立
        for r, rw, basis in self.readings_for(unit):
            inits = INITIALS.get(r.initial, [("", 0.2)])
            vowels = VOWELS.get(r.rhyme, [("a", 0.3)])
            coda_key = CODAS.get(r.rhyme, "")
            if r.tone == "入":
                coda_key = _ENTERING.get(coda_key, coda_key)
            codas = CODA_OPTIONS.get(coda_key, [("", 1.0)])
            for on, w1 in inits:
                glides = [("", 1.0)]
                if r.rounded and on and on not in ("p", "ph", "b", "bh", "m", "v"):
                    glides.append(("v", 0.6))  # 合口：莎 → sva、埵 → tva
                for gl, wg in glides:
                    for vo, w2 in vowels:
                        for co, w3 in codas:
                            w = rw * w1 * wg * w2 * w3 * 0.85  # 規則法略低於字記
                            if w < 0.05:
                                continue
                            add(Syl(on + gl, vo, co, w, f"{basis}：{r.initial}母→{on + gl or '（零聲母）'}，"
                                                         f"{r.rhyme}韻→{vo}{('，韻尾→' + co) if co else ''}"))
        for r, rw, basis in self.readings_for(unit):
            # 來母＋止攝（i）也用來譯梵語的 ṛ（如 阿彌利哆 amṛta 的「利」）
            if r.initial == "來" and VOWELS.get(r.rhyme, [("", 0)])[0][0] == "i":
                add(Syl("", "ṛ", "", 0.45 * rw, f"{basis}：來母止攝字譯 ṛ（音譯慣例）"))
        # 早期譯本常不標「二合」：一個字也可能只代表子音（彌利 → mṛ、悉眈 → siddh…），權重低
        heads = {}
        for sy in out.values():
            if sy.onset and sy.vowel and sy.onset not in heads:
                heads[sy.onset] = sy
        for on, sy in heads.items():
            add(Syl(on, "", "", sy.weight * 0.3, f"{sy.basis}；未標二合，推測只取子音"))
        return tuple(sorted(out.values(), key=lambda s: -s.weight))

    # ------------------------------------------------------------------
    def apply_notes(self, syls: list[Syl], notes: list[str]) -> list[Syl]:
        """引、重、輕、半音。"""
        joined = "".join(notes)
        res = []
        for s in syls:
            w, on, vo, co, basis = s.weight, s.onset, s.vowel, s.coda, s.basis
            if "引" in joined:
                if vo in LONG:
                    vo = LONG[vo]
                    basis += "；夾注「引」→長音"
                elif vo in ("e", "o", "ai", "au"):
                    basis += "；夾注「引」（e、o 本為長音）"
                else:
                    w *= 0.6
            elif vo in LONG:
                # 沒有「引」也可能是長音（許多譯本不標），保留但降權
                res.append(Syl(on, LONG[vo], co, w * 0.55, basis + "；未標「引」的長音推測"))
            if "重" in joined:
                if on in ASPIRATE:
                    on = ASPIRATE[on]
                    basis += "；夾注「重」→送氣"
                elif on not in DEASPIRATE:
                    w *= 0.7
            if "輕" in joined and on in DEASPIRATE:
                w *= 0.6
            if "半音" in joined:
                # 只取子音：聲母或音節尾
                if on:
                    res.append(Syl(on, "", "", w, basis + "；夾注「半音」→只取聲母"))
                if co:
                    res.append(Syl("", "", co, w * 0.8, basis + "；夾注「半音」→只取韻尾"))
                continue
            res.append(Syl(on, vo, co, w, basis))
        return res

    def options(self, units: list[Unit]) -> list[CharOptions]:
        """一句的每個音節位置的候選。二合、三合會把前面的字併進來。"""
        groups: list[CharOptions] = []
        i = 0
        # 先找出二合／三合的範圍：註記附在最後一字之後
        spans: list[tuple[int, int]] = []
        for k, u in enumerate(units):
            joined = "".join(u.notes)
            n = 3 if "三合" in joined else 2 if "二合" in joined else 1
            spans.append((max(0, k - n + 1), k) if n > 1 else (k, k))
        consumed: set[int] = set()
        merged: dict[int, tuple[int, int]] = {}
        for a, b in spans:
            if a < b:
                merged[a] = (a, b)
        while i < len(units):
            if i in merged:
                a, b = merged[i]
                groups.append(self._cluster(units[a: b + 1]))
                consumed.update(range(a, b + 1))
                i = b + 1
                continue
            u = units[i]
            syls = list(self._char_syllables(u.char, tuple(u.notes)))
            groups.append(CharOptions(u.char, list(u.notes), self.apply_notes(syls, u.notes)))
            i += 1
        for g in groups:
            g.options.sort(key=lambda s: -s.weight)
            g.options = g.options[:24]
        return groups

    def _cluster(self, units: list[Unit]) -> CharOptions:
        """二合：前字只取子音（含入聲尾），與末字合成一個音節。"""
        last = units[-1]
        heads: list[tuple[str, float, str]] = [("", 1.0, "")]
        for u in units[:-1]:
            new = []
            cons: dict[str, tuple[float, str]] = {}
            for s in self._char_syllables(u.char, ()):
                # 前字的子音：聲母（有入聲尾時，聲母＋韻尾也可能，如 訥 → d）
                onset = s.onset[:-1] if len(s.onset) > 1 and s.onset.endswith("v") else s.onset
                for c, w in ((onset, s.weight), (s.coda, s.weight * 0.5)):
                    if c and (c not in cons or cons[c][0] < w):
                        cons[c] = (w, f"{u.char}→{c}")
            for h, hw, hb in heads:
                for c, (w, b) in sorted(cons.items(), key=lambda x: -x[1][0])[:6]:
                    new.append((h + c, hw * w, (hb + "，" if hb else "") + b))
            heads = new or heads
        tail = self.apply_notes(list(self._char_syllables(last.char, ())), last.notes)
        opts = []
        for h, hw, hb in heads:
            for s in tail[:10]:
                onset = s.onset
                # 二合常見的寫法：前字子音＋後字（v、y、r…），重複的子音合併
                cl = h + onset if not h.endswith(onset) or not onset else h
                opts.append(Syl(cl, s.vowel, s.coda, hw * s.weight,
                                f"夾注「二合」：{hb}＋{last.char}→{s.text}（{s.basis}）"))
        hanzi = "".join(u.char for u in units)
        notes = [n for u in units for n in u.notes]
        return CharOptions(hanzi, notes, opts)


@lru_cache(maxsize=1)
def default_model() -> PhoneticModel:
    from .reference import learned_syllables, load_references

    return PhoneticModel(learned=learned_syllables(load_references()))
