"""IAST → 悉曇體（Unicode Siddham，U+11580–U+115FF）。

使用 indic-transliteration 的 siddham 方案；顯示時需要 Noto Sans Siddham 字型。
注意：
- oṃ 依悉曇慣例寫成 o + candrabindu（𑖌𑖼）。
- Unicode 悉曇沒有 ḷ、ḹ 的母音符號，子音後的 ḷ 以「子音＋virāma＋la＋i」近似（套件行為）。
- 悉曇沒有 avagraha，撇號原樣保留。
"""

from __future__ import annotations

from mantra.script.devanagari import _convert

SIDDHAM_CANDRABINDU = "\U000115BC"


def to_siddham(text: str) -> str:
    return _convert(text, "siddham", SIDDHAM_CANDRABINDU)
