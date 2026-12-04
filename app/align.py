"""跨版本咒句對齊。

不同譯者用字差異很大（伽梵達摩「婆盧羯帝」vs 不空「嚩路枳帝」），
因此先把每個漢字映射到梵語聲母類別，再以動態規劃做「多句對多句」的對齊。
"""
from __future__ import annotations

from dataclasses import dataclass

CLASSES = {
    "r": "囉羅攞盧嚕路嚧唎哩利栗㗚囇𭋸囒𭌚邏黎梨隸",
    "p": "嚩婆皤罰鉢菩冐冒沒波佛伴部跛播韈沫勃朋跋䤈𨢘鑁畔毘",
    "h": "賀訶喝醯呬護呼𠶹紇吽虎",
    "s": "娑薩悉素蘇數室濕捨舍輸戍沙灑瑟爍僧塞設寫商勝嘇糝",
    "y": "野夜㖿耶也曳演喻庾寅焰移夷孕琰藥",
    "m": "摩麼莫謨無蒙𤚥彌弭銘曼滿漫母穆目梅昧咩懞慕",
    "n": "南曩那娜尼抳𩕳喃諾你儞儜拏祢寧",
    "t": "怛哆跢帝底提地埵達陀馱䭾度豆特恃都殿鈿姪他體吒姹捺墀咄",
    "k": "迦羯吉枳計矩俱誐伽謹建謇訖佉揭劒藝儗𭌇羯葛",
    "c": "遮者左作拶闍逝惹𠰒𠆙",
    "a": "唵阿伊烏",
}
KEY = {ch: c for c, chars in CLASSES.items() for ch in chars}


def phonetic_key(s: str) -> str:
    return "".join(KEY.get(ch, "") for ch in s)


def _lcs(a: str, b: str) -> int:
    if not a or not b:
        return 0
    row = [0] * (len(b) + 1)
    for ca in a:
        prev = 0
        for j, cb in enumerate(b, 1):
            cur = row[j]
            row[j] = prev + 1 if ca == cb else max(row[j], row[j - 1])
            prev = cur
    return row[-1]


def similarity(a: str, b: str) -> float:
    x, y = phonetic_key(a), phonetic_key(b)
    return 2 * _lcs(x, y) / (len(x) + len(y)) if x or y else 0.0


@dataclass
class Link:
    a_start: int
    a_len: int
    b_start: int
    b_len: int
    score: float


def align(A: list[str], B: list[str], gap: float = -0.35, max_group: int = 3) -> list[Link]:
    """把 B 的句子對到 A。允許 1–3 句對 1–3 句，也允許單邊空缺。"""
    n, m = len(A), len(B)
    NEG = float("-inf")
    S = [[NEG] * (m + 1) for _ in range(n + 1)]
    P: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    S[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            v = S[i][j]
            if v == NEG:
                continue

            def up(ii, jj, s, k, l, sc=0.0):
                if s > S[ii][jj]:
                    S[ii][jj] = s
                    P[ii][jj] = (i, j, k, l, sc)

            if i < n:
                up(i + 1, j, v + gap, 1, 0)
            if j < m:
                up(i, j + 1, v + gap, 0, 1)
            for k in range(1, max_group + 1):
                if i + k > n:
                    break
                a = "".join(A[i:i + k])
                ka = len(phonetic_key(a))
                for l in range(1, max_group + 1):
                    if j + l > m:
                        break
                    b = "".join(B[j:j + l])
                    sim = similarity(a, b)
                    w = sim * (ka + len(phonetic_key(b))) / 2 / max(k, l) ** 0.15 - 0.15 * (k + l - 2)
                    up(i + k, j + l, v + w, k, l, sim)
    links: list[Link] = []
    i, j = n, m
    while i or j:
        pi, pj, k, l, sc = P[i][j]
        links.append(Link(pi, k, pj, l, round(sc, 3)))
        i, j = pi, pj
    links.reverse()
    return links


def project(A: list[str], B: list[str]) -> list[dict | None]:
    """以 A 的句子為主軸，回傳每句 A 對應的 B 片段。"""
    out: list[dict | None] = [None] * len(A)
    for ln in align(A, B):
        if not ln.a_len:
            continue
        text = " / ".join(B[ln.b_start:ln.b_start + ln.b_len])
        for x in range(ln.a_len):
            out[ln.a_start + x] = {
                "text": text if ln.b_len else "",
                "b_range": [ln.b_start, ln.b_start + ln.b_len],
                "continued": x > 0,
                "span": ln.a_len,
                "score": ln.score,
            }
    return out
