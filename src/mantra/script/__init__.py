"""第 7 步：IAST 轉寫為注音、天城體、悉曇體（Phase 2）。"""

from mantra.script.devanagari import to_devanagari
from mantra.script.iast import normalize, syllabify, syllable_string
from mantra.script.siddham import to_siddham
from mantra.script.zhuyin import to_zhuyin

TARGETS = {
    "iast": ("IAST", normalize),
    "syllables": ("音節", syllable_string),
    "zhuyin": ("注音", to_zhuyin),
    "deva": ("天城體", to_devanagari),
    "siddham": ("悉曇體", to_siddham),
}
ALIASES = {"devanagari": "deva", "sidd": "siddham", "bopomofo": "zhuyin", "syl": "syllables"}


def transliterate(text: str, targets: list[str], *, zhuyin_style: str | None = None) -> dict[str, str]:
    out = {}
    for t in targets:
        key = ALIASES.get(t.strip().lower(), t.strip().lower())
        if key not in TARGETS:
            raise ValueError(f"不支援的目標：{t}（可用：{', '.join(TARGETS)}）")
        out[key] = to_zhuyin(text, style=zhuyin_style) if key == "zhuyin" else TARGETS[key][1](text)
    return out


__all__ = ["transliterate", "to_devanagari", "to_siddham", "to_zhuyin", "syllabify", "syllable_string", "normalize", "TARGETS"]
