"""IAST → 注音符號。對照表在 config/zhuyin_map.yaml，可自行修改。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from mantra.paths import CONFIG_DIR
from mantra.script.iast import Syllable, syllabify

_LABIAL = {"p", "ph", "b", "bh", "m", "v"}
_VELAR = {"k", "kh", "g", "gh", "ṅ", "h"}
# 其他子音（舌尖、捲舌、顎音、半母音、噝音）都算 dental


@lru_cache(maxsize=4)
def load_map(path: str | None = None) -> dict:
    p = Path(path) if path else CONFIG_DIR / "zhuyin_map.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


class ZhuyinError(ValueError):
    pass


def _lookup(table: dict, key: str, what: str) -> str:
    if key not in table:
        raise ZhuyinError(f"注音對照表缺少{what}「{key}」，請在 config/zhuyin_map.yaml 補上")
    return table[key]


def _anusvara(m: dict, next_onset: str | None) -> str:
    base = m["modifiers"]["ṃ"]
    if not m.get("anusvara_assimilation") or not next_onset:
        return base
    before = m["anusvara_before"]
    if next_onset in _LABIAL:
        return before["labial"]
    if next_onset in _VELAR:
        return before["velar"]
    return before["dental"]


def syllable_to_zhuyin(s: Syllable, m: dict, next_onset: str | None = None) -> str:
    out = [_lookup(m["consonants"], c, "子音") for c in s.onset]
    if s.vowel:
        out.append(_lookup(m["vowels"], s.vowel, "母音"))
    for c in s.coda:
        if c == "ṃ":
            out.append(_anusvara(m, next_onset))
        elif c in m["modifiers"]:
            out.append(m["modifiers"][c])
        else:
            out.append(_lookup(m["consonants"], c, "子音"))
    return "".join(out)


def to_zhuyin(text: str, *, map_path: str | None = None, style: str | None = None) -> str:
    """style：注音寫法（見 mantra.settings.ZHUYIN_STYLES）；不指定時用設定頁選的預設寫法。"""
    if map_path is None:
        from mantra.settings import zhuyin_map_path

        map_path = zhuyin_map_path(style)
    m = load_map(map_path)
    words = syllabify(text)
    # 攤平，方便查「下一個音節的聲母」（ṃ 同化用，可跨詞）
    flat = [s for w in words for s in w]
    idx = 0
    out_words = []
    for w in words:
        parts = []
        for s in w:
            nxt = flat[idx + 1].onset[0] if idx + 1 < len(flat) and flat[idx + 1].onset else None
            parts.append(syllable_to_zhuyin(s, m, nxt))
            idx += 1
        out_words.append(m.get("syllable_separator", " ").join(parts))
    return m.get("word_separator", " / ").join(out_words)
