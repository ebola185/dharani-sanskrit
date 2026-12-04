"""IAST → 天城體（Devanāgarī），使用 indic-transliteration 套件。"""

from __future__ import annotations

from indic_transliteration import sanscript

from mantra.script.iast import CANDRABINDU, normalize

DEVA_CANDRABINDU = "ँ"  # ँ
OM_LIGATURE = "ॐ"  # ॐ


def _convert(text: str, scheme: str, candrabindu: str) -> str:
    # 套件不認得 m̐，先切開分別轉寫再補上 candrabindu
    parts = normalize(text).split(CANDRABINDU)
    return candrabindu.join(sanscript.transliterate(p, sanscript.IAST, scheme) for p in parts)


def to_devanagari(text: str, *, om_ligature: bool = True) -> str:
    """om_ligature=True 時 oṃ 寫成 ॐ（咒語慣例），False 時寫成 ओं。"""
    out = _convert(text, sanscript.DEVANAGARI, DEVA_CANDRABINDU)
    if not om_ligature:
        out = out.replace(OM_LIGATURE, "ओं")
    return out
