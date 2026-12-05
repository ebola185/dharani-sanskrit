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


def _map_for(map_path: str | None, style: str | None) -> dict:
    if map_path is not None:
        return load_map(map_path)
    from mantra.settings import zhuyin_map

    return zhuyin_map(style)


def zhuyin_words(text: str, *, map_path: str | None = None, style: str | None = None) -> list[list[tuple[str, str]]]:
    """逐詞、逐音節轉寫：[[(IAST 音節, 注音), …], …]。直書顯示用。"""
    m = _map_for(map_path, style)
    words = syllabify(text)
    # 攤平，方便查「下一個音節的聲母」（ṃ 同化用，可跨詞）
    flat = [s for w in words for s in w]
    idx = 0
    out = []
    for w in words:
        parts = []
        for s in w:
            nxt = flat[idx + 1].onset[0] if idx + 1 < len(flat) and flat[idx + 1].onset else None
            parts.append((s.text, syllable_to_zhuyin(s, m, nxt)))
            idx += 1
        out.append(parts)
    return out


def to_zhuyin(text: str, *, map_path: str | None = None, style: str | None = None) -> str:
    """橫排文字版。style：注音寫法（見 mantra.settings.ZHUYIN_STYLES）；不指定時用設定頁選的預設寫法。"""
    m = _map_for(map_path, style)
    words = zhuyin_words(text, map_path=map_path, style=style)
    return m.get("word_separator", " / ").join(
        m.get("syllable_separator", " ").join(z for _, z in w) for w in words)


_UNIT_RE = None


def vertical_units(z: str) -> list[str]:
    """把一個音節的注音拆成直書時每一格要放的單位：附加記號（ˉ ˬ ˳ ʰ ﾞ ~ . ˞ 與組合符號）跟著前一個字，
    「(氣)」這類括號整組算一格。"""
    import re

    global _UNIT_RE
    if _UNIT_RE is None:
        _UNIT_RE = re.compile(r"\([^)]*\)|[^ˉˬ˳ʰﾞ~.˞̀-ͯ][ˉˬ˳ʰﾞ~.˞̀-ͯ]*|.")
    return _UNIT_RE.findall(z)
