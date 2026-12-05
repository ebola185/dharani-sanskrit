"""咒語名稱的顯示：使用者貼整段咒文時，名稱可能長達數百字，畫面上只顯示開頭。"""
from __future__ import annotations

import re

_NOTE_RE = re.compile(r"[\(（][^\)）]*[\)）]")


def short_name(name: str | None, limit: int = 16) -> str:
    """去掉夾注與空白後，超過 limit 字就截斷加「…」。"""
    s = (name or "").strip()
    if len(s) <= limit:
        return s
    s = re.sub(r"\s+", "", _NOTE_RE.sub("", s))
    return s if len(s) <= limit else s[:limit] + "…"
