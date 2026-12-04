"""跨版本對齊：以中古音相似度做 Needleman–Wunsch，再漸進式合併成多序列對齊。

計分：兩字的語音相似度 s（0–1，見 variants/normalize.py）換算成 2s²−1，
同字 +1、音近字接近 +1、不相干的字 −1；空格（增字、缺字）罰分 GAP。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mantra.segment.splitter import Segment, Unit
from mantra.variants.normalize import Phonology, default_phonology

GAP = -0.6
SAME_SOUND = 0.85  # 相似度達此值算「音近換字」

# 差異種類
SAME = "same"  # 同字
SOUND = "sound"  # 換字（音近）
SUBST = "subst"  # 換字（音不近）
INSERT = "insert"  # 增字（參考版本沒有）
DELETE = "delete"  # 缺字（此版本沒有）
DIFF_LABELS = {SAME: "同", SOUND: "換字（音近）", SUBST: "換字", INSERT: "增字", DELETE: "缺字",
               "order": "順序不同"}


def _score(ph: Phonology, a: str, b: str) -> float:
    # 平方讓「半像」的字得負分，避免為了湊對而錯位（例：莎婆訶 對 僧莎呵）
    return 2 * ph.similarity(a, b) ** 2 - 1


def needleman_wunsch(a: list[str], b: list[str], ph: Phonology | None = None, *, gap: float = GAP,
                     free_end_b: bool = False) -> tuple[float, list[tuple[int | None, int | None]]]:
    """兩兩全域對齊。free_end_b=True 時 b 頭尾的空格不罰分（在長段落中找短咒）。

    回傳（分數, [(a 的索引或 None, b 的索引或 None), …]）。
    """
    ph = ph or default_phonology()
    n, m = len(a), len(b)
    S = [[0.0] * (m + 1) for _ in range(n + 1)]
    T = [[0] * (m + 1) for _ in range(n + 1)]  # 0 對角、1 上（a 對空）、2 左（b 對空）
    for i in range(1, n + 1):
        S[i][0], T[i][0] = i * gap, 1
    for j in range(1, m + 1):
        S[0][j], T[0][j] = (0.0 if free_end_b else j * gap), 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d = S[i - 1][j - 1] + _score(ph, a[i - 1], b[j - 1])
            u = S[i - 1][j] + gap
            left = S[i][j - 1] + (0.0 if free_end_b and i == n else gap)
            best = max(d, u, left)
            S[i][j], T[i][j] = best, (0 if best == d else 1 if best == u else 2)
    path = []
    i, j = n, m
    while i > 0 or j > 0:
        t = T[i][j]
        if i > 0 and j > 0 and t == 0:
            path.append((i - 1, j - 1)); i -= 1; j -= 1
        elif i > 0 and (t == 1 or j == 0):
            path.append((i - 1, None)); i -= 1
        else:
            path.append((None, j - 1)); j -= 1
    path.reverse()
    return S[n][m], path


def pair_similarity(a: list[str], b: list[str], ph: Phonology | None = None) -> float:
    """兩串字的整體相似度 0–1：對齊後語音相似度總和 ÷ 較長者字數。"""
    ph = ph or default_phonology()
    if not a or not b:
        return 0.0
    _, path = needleman_wunsch(a, b, ph)
    total = sum(ph.similarity(a[i], b[j]) for i, j in path if i is not None and j is not None)
    return total / max(len(a), len(b))


def locate(seed: list[str], text: list[str], ph: Phonology | None = None) -> tuple[float, int, int]:
    """在較長的 text 中找最像 seed 的片段。回傳（相似度, 起點, 終點（含））。"""
    ph = ph or default_phonology()
    if not seed or not text:
        return 0.0, 0, -1
    _, path = needleman_wunsch(seed, text, ph, free_end_b=True)
    js = [j for i, j in path if i is not None and j is not None]
    if not js:
        return 0.0, 0, -1
    start, end = min(js), max(js)
    return pair_similarity(seed, text[start: end + 1], ph), start, end


# ---------------------------------------------------------------------------
# 多序列對齊
# ---------------------------------------------------------------------------

@dataclass
class MSA:
    names: list[str]  # 版本名稱
    columns: list[list[Unit | None]]  # 每欄：各版本的字（或 None）

    def row_of(self, k: int) -> list[Unit | None]:
        return [col[k] for col in self.columns]


def _profile_score(ph: Phonology, col: list[Unit | None], u: Unit) -> float:
    vals = [_score(ph, x.char, u.char) for x in col if x is not None]
    return sum(vals) / len(vals) if vals else GAP


def _align_to_profile(ph: Phonology, cols: list[list[Unit | None]], seq: list[Unit], width: int,
                      gap: float = GAP) -> list[list[Unit | None]]:
    n, m = len(cols), len(seq)
    S = [[0.0] * (m + 1) for _ in range(n + 1)]
    T = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        S[i][0], T[i][0] = i * gap, 1
    for j in range(1, m + 1):
        S[0][j], T[0][j] = j * gap, 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d = S[i - 1][j - 1] + _profile_score(ph, cols[i - 1], seq[j - 1])
            u = S[i - 1][j] + gap
            left = S[i][j - 1] + gap
            best = max(d, u, left)
            S[i][j], T[i][j] = best, (0 if best == d else 1 if best == u else 2)
    out = []
    i, j = n, m
    while i > 0 or j > 0:
        t = T[i][j]
        if i > 0 and j > 0 and t == 0:
            out.append(cols[i - 1] + [seq[j - 1]]); i -= 1; j -= 1
        elif i > 0 and (t == 1 or j == 0):
            out.append(cols[i - 1] + [None]); i -= 1
        else:
            out.append([None] * width + [seq[j - 1]]); j -= 1
    out.reverse()
    return out


def progressive_align(names: list[str], seqs: list[list[Unit]], ph: Phonology | None = None,
                      reference: int | None = None) -> MSA:
    """漸進式多序列對齊：先找與其他版本最相似的版本當中心，再依相似度逐一加入。"""
    ph = ph or default_phonology()
    k = len(seqs)
    chars = [[u.char for u in s] for s in seqs]
    sim = [[1.0] * k for _ in range(k)]
    for i in range(k):
        for j in range(i + 1, k):
            sim[i][j] = sim[j][i] = pair_similarity(chars[i], chars[j], ph)
    center = reference if reference is not None else max(range(k), key=lambda i: sum(sim[i]))
    order = [center] + sorted((i for i in range(k) if i != center), key=lambda i: -sim[center][i])
    cols: list[list[Unit | None]] = [[u] for u in seqs[center]]
    for width, idx in enumerate(order[1:], 1):
        cols = _align_to_profile(ph, cols, seqs[idx], width)
    # 依原本的版本順序重排每欄
    pos = {v: p for p, v in enumerate(order)}
    cols = [[c[pos[v]] for v in range(k)] for c in cols]
    return MSA(names, cols)


# ---------------------------------------------------------------------------
# 句對照表
# ---------------------------------------------------------------------------

@dataclass
class Cell:
    units: list[Unit | None]  # 這一句在此版本的字（None = 缺字）
    diffs: list[str]  # 每欄的差異種類（相對於參考版本）
    flags: set[str] = field(default_factory=set)  # 例如 {"order"}

    @property
    def text(self) -> str:
        return "".join(u.text for u in self.units if u is not None)

    @property
    def hanzi(self) -> str:
        return "".join(u.char for u in self.units if u is not None)


@dataclass
class Row:
    index: int  # 第幾句（依參考版本）
    label: str  # 參考版本的原文句數
    cells: list[Cell]


@dataclass
class AlignmentTable:
    names: list[str]
    reference: int
    rows: list[Row]
    msa: MSA


def classify(ph: Phonology, ref: Unit | None, u: Unit | None) -> str:
    if ref is None and u is None:
        return SAME
    if ref is None:
        return INSERT
    if u is None:
        return DELETE
    if ref.char == u.char:
        return SAME
    return SOUND if ph.similarity(ref.char, u.char) >= SAME_SOUND else SUBST


def build_table(names: list[str], versions: list[list[Segment]], ph: Phonology | None = None,
                reference: int | None = None) -> AlignmentTable:
    """把各版本對齊成「列 = 句子、欄 = 版本」的表。

    句子以參考版本的分句為準；未指定時，取有原文句數夾注且句數最多的版本，
    否則取與其他版本最相似的版本。
    """
    ph = ph or default_phonology()
    seqs = [[u for s in segs for u in s.units] for segs in versions]
    if reference is None:
        numbered = [i for i, v in enumerate(versions) if v and v[0].basis == "number"]
        if numbered:
            reference = max(numbered, key=lambda i: len(versions[i]))
    msa = progressive_align(names, seqs, ph, reference)
    if reference is None:
        k = len(seqs)
        reference = max(range(k), key=lambda i: sum(
            pair_similarity([u.char for u in seqs[i]], [u.char for u in seqs[j]], ph) for j in range(k)))

    # 參考版本每個字屬於第幾句
    seg_of: dict[int, int] = {}
    n = 0
    for si, seg in enumerate(versions[reference]):
        for _ in seg.units:
            seg_of[n] = si
            n += 1
    # 每欄歸到哪一句：參考版本有字就用它的句；沒有就跟前一欄（開頭則跟後一欄）
    col_seg: list[int | None] = []
    ref_pos = 0
    for col in msa.columns:
        if col[reference] is not None:
            col_seg.append(seg_of[ref_pos]); ref_pos += 1
        else:
            col_seg.append(None)
    # 參考版本沒有的欄（增字）：若在其他版本是句首，歸下一句；否則歸上一句
    starts = {id(seg.units[0]) for v, segs in enumerate(versions) if v != reference for seg in segs if seg.units}
    nxt: list[int | None] = [None] * len(col_seg)
    upcoming = None
    for i in range(len(col_seg) - 1, -1, -1):
        if col_seg[i] is not None:
            upcoming = col_seg[i]
        nxt[i] = upcoming
    last = None
    forward = False
    for i, s in enumerate(col_seg):
        if s is not None:
            last, forward = s, False
            continue
        units = [u for u in msa.columns[i] if u is not None]
        if any(id(u) in starts for u in units):
            forward = True
        col_seg[i] = nxt[i] if (forward or last is None) and nxt[i] is not None else last
    first = next((s for s in col_seg if s is not None), 0)
    col_seg = [first if s is None else s for s in col_seg]

    rows = []
    for si, seg in enumerate(versions[reference]):
        idxs = [c for c, s in enumerate(col_seg) if s == si]
        cells = []
        for v in range(len(versions)):
            units = [msa.columns[c][v] for c in idxs]
            diffs = [classify(ph, msa.columns[c][reference], msa.columns[c][v]) for c in idxs]
            cells.append(Cell(units, diffs))
        rows.append(Row(si + 1, seg.label, cells))
    _flag_order(ph, versions, rows, reference, col_seg, msa)
    return AlignmentTable(names, reference, rows, msa)


def _flag_order(ph: Phonology, versions: list[list[Segment]], rows: list[Row], reference: int,
                col_seg: list[int], msa: MSA) -> None:
    """順序不同：某句在此版本對不上（相似度 < 0.5），但此版本在別的位置有一句與它很像（≥ 0.8）。"""
    ref_chars = [[u.char for u in s.units] for s in versions[reference]]
    for v, segs in enumerate(versions):
        if v == reference:
            continue
        # 此版本第 k 個字落在哪一列
        unit_row: list[int] = []
        for c, col in enumerate(msa.columns):
            if col[v] is not None:
                unit_row.append(col_seg[c])
        seg_rows, pos = [], 0
        for seg in segs:
            rs = unit_row[pos: pos + len(seg.units)]
            pos += len(seg.units)
            seg_rows.append(max(set(rs), key=rs.count) if rs else -1)
        for r, row in enumerate(rows):
            cell = row.cells[v]
            if pair_similarity([u.char for u in cell.units if u], ref_chars[r], ph) >= 0.5:
                continue
            for seg, sr in zip(segs, seg_rows):
                if sr != r and pair_similarity([u.char for u in seg.units], ref_chars[r], ph) >= 0.8:
                    cell.flags.add("order")
                    if 0 <= sr < len(rows):
                        rows[sr].cells[v].flags.add("order")
                    break
