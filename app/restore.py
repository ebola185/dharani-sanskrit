"""梵語還原：先查人工校訂資料，查不到時用音譯字表自動提議 IAST。

自動提議的方法：
1. 先比對常見固定詞（南無、娑婆訶、怛姪他…）。
2. 其餘逐字查「漢字 → 梵語音節」表。
3. 依不空系音註調整：「二合」把該字的母音去掉，與下一字合成子音群；「引」把母音拉長。
這只是初稿，供校訂者修改，信心一律標為低。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .translit import transliterate

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# 常見固定詞（長的優先比對）
PHRASES = {
    "南無": "namo", "曩謨": "namo", "曩莫": "namaḥ", "娜謨": "namo", "那謨": "namo",
    "娑婆訶": "svāhā", "莎婆訶": "svāhā", "娑嚩賀": "svāhā", "薩嚩賀": "svāhā", "娑訶": "svāhā", "沙訶": "svāhā", "莎訶": "svāhā",
    "怛姪他": "tadyathā", "怛你也他": "tadyathā", "怛儞也他": "tadyathā", "怛姪哆": "tadyathā",
    "菩提薩埵": "bodhisattva", "菩提薩跢": "bodhisattva", "冐地薩怛嚩": "bodhisattva",
    "摩訶": "mahā", "摩賀": "mahā", "唵": "oṃ", "吽": "hūṃ", "泮吒": "phaṭ", "發吒": "phaṭ",
    "三藐三菩陀": "samyaksaṃbuddha", "阿囉訶帝": "arhate", "怛他揭多": "tathāgata", "怛他蘗多": "tathāgata",
}

SYL = {
    # 母音起首
    "阿": "a", "伊": "i", "烏": "u", "翳": "e", "污": "o", "夷": "i", "移": "i", "醫": "i",
    # k 類
    "迦": "ka", "羯": "ka", "葛": "ka", "吉": "ki", "枳": "ki", "計": "ke", "矩": "ku", "俱": "ku", "拘": "ku", "句": "ku",
    "佉": "kha", "誐": "ga", "伽": "ga", "蘗": "ga", "揭": "ga", "儗": "gi", "藝": "ge", "建": "kaṇ", "謹": "kaṇ", "訖": "k",
    # c 類
    "遮": "ca", "者": "ca", "左": "ca", "作": "ca", "拶": "ca", "唧": "ci", "闍": "ja", "惹": "ja", "逝": "je", "𠰒": "ji",
    # ṭ / t 類
    "吒": "ṭa", "姹": "ṭha", "怛": "ta", "哆": "ta", "跢": "ta", "多": "ta", "帝": "te", "底": "ti", "低": "ti", "睇": "te",
    "都": "tu", "覩": "tu", "他": "tha", "陀": "dha", "馱": "dha", "䭾": "dha", "達": "dha", "提": "dhi", "地": "dhi",
    "度": "dhu", "杜": "du", "豆": "du", "特": "dhu", "墀": "ṭhi", "埵": "tva", "娜": "na", "捺": "nda",
    # n 類
    "那": "na", "曩": "na", "南": "na", "拏": "ṇa", "尼": "ni", "抳": "ṇi", "你": "ni", "儞": "ni", "寧": "ni", "𩕳": "nī", "喃": "nāṃ", "諾": "no",
    # p / b / bh / v
    "波": "pa", "鉢": "pa", "跛": "pa", "播": "pa", "頗": "pha", "泮": "pha", "婆": "bha", "皤": "bha", "跋": "ba",
    "毘": "bi", "部": "bhū", "菩": "bo", "冐": "bo", "冒": "bo", "勃": "bu", "沒": "bu", "佛": "bu", "嚩": "va", "罰": "va", "韈": "va",
    "尾": "vi", "微": "vi", "伴": "baṃ", "朋": "bhaṃ", "畔": "bhan",
    # m
    "摩": "ma", "麼": "ma", "莫": "ma", "謨": "mo", "無": "mo", "母": "mu", "穆": "mu", "目": "mu", "弭": "mi", "殿": "dyan", "鈿": "dyan", "彌": "mi",
    "銘": "me", "咩": "me", "梅": "mai", "昧": "mai", "蒙": "moṃ", "懞": "maṃ", "曼": "man", "滿": "man", "漫": "man", "𤚥": "maṃ",
    # y r l v
    "野": "ya", "夜": "ya", "耶": "ya", "也": "ya", "㖿": "ya", "曳": "ye", "演": "yan", "喻": "yo", "庾": "yu", "孕": "yaṃ", "琰": "yaṃ",
    "囉": "ra", "羅": "ra", "攞": "la", "邏": "la", "哩": "ri", "唎": "ri", "利": "ri", "里": "ri", "栗": "ri", "𭋸": "re",
    "嚧": "ru", "嚕": "ru", "盧": "ro", "路": "lo", "魯": "ru", "囇": "le", "隸": "le", "黎": "li",
    # 擦音
    "薩": "sa", "娑": "sa", "莎": "sa", "沙": "ṣa", "灑": "ṣa", "捨": "śa", "舍": "śa", "設": "śa", "爍": "śa", "室": "śi",
    "濕": "ś", "悉": "si", "素": "su", "蘇": "su", "數": "ṣu", "輸": "śu", "戍": "śu", "瑟": "ṣ", "僧": "saṃ", "塞": "s", "寫": "sya",
    "商": "śaṅ", "勝": "śaṃ", "嘇": "saṃ", "糝": "saṃ",
    # h
    "訶": "ha", "賀": "ha", "喝": "ha", "呵": "ha", "醯": "he", "呬": "hi", "護": "hu", "呼": "hu", "紇": "h", "𠶹": "hṛ",
}

VOWEL_MARKS = "aāiīuūeoṛ"
LONG = {"a": "ā", "i": "ī", "u": "ū"}


def _strip_vowel(s: str) -> str:
    while s and s[-1] in VOWEL_MARKS + "ṃ":
        s = s[:-1]
    return s


def propose_iast(text: str, notes: list[dict] | None = None) -> dict:
    """回傳 {"iast": ..., "units": [[漢字, 音節], ...], "unknown": [...]}。"""
    notes = notes or []
    after: dict[int, list[str]] = {}
    for n in notes:
        after.setdefault(n["pos"], []).append(n["text"])

    units: list[list[str]] = []
    unknown: list[str] = []
    i = 0
    while i < len(text):
        hit = next((p for p in sorted(PHRASES, key=len, reverse=True) if text.startswith(p, i)), None)
        if hit:
            units.append([hit, PHRASES[hit]])
            i += len(hit)
        else:
            ch = text[i]
            syl = SYL.get(ch)
            if syl is None:
                unknown.append(ch)
                syl = "?"
            units.append([ch, syl])
            i += 1
        for note in after.get(i, []):
            k = {"二合": 2, "三合": 3}.get(note)
            if k and len(units) >= k:  # 不空系音註：前 k 字合成一個子音群
                for u in units[-k:-1]:
                    u[1] = _strip_vowel(u[1])
                if units[-1][1] in ("ri", "rī"):
                    units[-1][1] = "ṛ"
            elif note == "引" and units[-1][1] and units[-1][1][-1] in LONG:
                units[-1][1] = units[-1][1][:-1] + LONG[units[-1][1][-1]]
    iast = "".join(u[1] for u in units)
    return {"iast": iast, "units": units, "unknown": sorted(set(unknown))}


@lru_cache
def load_curated() -> dict[str, dict]:
    """data/curated/*.json：{ "work": "T1060", "phrases": [{"zh":..., "iast":..., "words": [...], ...}] }"""
    out = {}
    for f in sorted((DATA_DIR / "curated").glob("*.json")):
        d = json.loads(f.read_text("utf-8"))
        out[d["id"]] = d
    return out


def curated_index() -> dict[str, dict]:
    """以漢字句為鍵的校訂索引（同一句在不同咒中出現時取第一筆）。"""
    idx: dict[str, dict] = {}
    for d in load_curated().values():
        for p in d["phrases"]:
            idx.setdefault(p["zh"], {**p, "source": d["id"]})
    return idx


def restore_phrase(text: str, notes: list[dict] | None = None) -> dict:
    cur = curated_index().get(text)
    if cur:
        return {"method": "curated", "confidence": cur["confidence"], "iast": cur["iast"], "words": cur["words"],
                "note": cur.get("note", ""), "source": cur["source"], **{"scripts": transliterate(cur["iast"])}}
    prop = propose_iast(text, notes)
    return {"method": "auto", "confidence": 1, "iast": prop["iast"], "words": [], "units": prop["units"],
            "unknown": prop["unknown"], "note": "自動音譯初稿，待校訂", "scripts": transliterate(prop["iast"])}
