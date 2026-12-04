"""建立 data/phonology/ 的中古漢語讀音表。

資料來源：
1. 《廣韻》音韻地位：nk2028/qieyun-data 的 韻書/廣韻.csv（CC0 1.0）
   https://github.com/nk2028/qieyun-data
2. 漢字部件拆解：cjkvi/cjkvi-ids 的 ids.txt（源自 CHISE 計畫，GPLv2）
   https://github.com/cjkvi/cjkvi-ids
   只用來找出「口、亻、扌」等偏旁加聲旁的音譯用字（如 嚩 = 口 + 縛），
   讓不在《廣韻》裡的咒語用字也能查到讀音。

用法：python scripts/build_phonology.py
"""

from __future__ import annotations

import csv
import io
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "phonology"
GY_URL = "https://raw.githubusercontent.com/nk2028/qieyun-data/main/%E9%9F%BB%E6%9B%B8/%E5%BB%A3%E9%9F%BB.csv"
IDS_URL = "https://raw.githubusercontent.com/cjkvi/cjkvi-ids/master/ids.txt"
# 音譯時常加在聲旁左邊、本身不表音的偏旁
SEMANTIC_RADICALS = {"口", "亻", "扌"}


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "mantra-tool/0.1 (build_phonology)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    readings: dict[str, list[str]] = defaultdict(list)
    for row in csv.DictReader(io.StringIO(fetch(GY_URL))):
        ch, pos = row["字頭"], row["音韻地位"]
        if len(ch) == 1 and pos and pos not in readings[ch]:
            readings[ch].append(pos)
    with open(OUT / "guangyun.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("# 字\t音韻地位（多音以 ; 分隔）｜來源：nk2028/qieyun-data 廣韻.csv（CC0）\n")
        for ch in sorted(readings):
            f.write(f"{ch}\t{';'.join(readings[ch])}\n")
    print(f"guangyun.tsv：{len(readings)} 字", file=sys.stderr)

    comps = []
    for line in fetch(IDS_URL).splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or line.startswith(("#", ";")):
            continue
        ch, ids = parts[1], parts[2]
        if ch in readings or len(ids) != 3 or ids[0] != "⿰":
            continue
        radical, phonetic = ids[1], ids[2]
        if radical in SEMANTIC_RADICALS and phonetic in readings:
            comps.append((ch, phonetic, radical))
    with open(OUT / "phonetic_components.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("# 字\t聲旁\t偏旁｜來源：cjkvi/cjkvi-ids ids.txt（CHISE，GPLv2），只收《廣韻》未收、偏旁為口亻扌者\n")
        for ch, ph, rad in sorted(comps):
            f.write(f"{ch}\t{ph}\t{rad}\n")
    print(f"phonetic_components.tsv：{len(comps)} 字", file=sys.stderr)


if __name__ == "__main__":
    main()
