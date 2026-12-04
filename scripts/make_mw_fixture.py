"""從完整的 mw.txt 擷取測試用的小字典（tests/fixtures/mw_subset.txt）。

用法：python scripts/make_mw_fixture.py data/lexicon/mw.txt
內容出自 Monier-Williams (Cologne Digital Sanskrit Dictionaries, CC BY-NC-SA 3.0)。
"""

import sys
from pathlib import Path

from mantra.morphology.lexicon import slp1_to_iast

WORDS = """gata pāra pāragata saṃgata sam bodhi bodha svāhā maṇi padma maṇipadma om hūm namas
ratna traya ratnatraya bhagavat gam hṛ dhṛ dhara hara muc muñc kṛ tathāgata tathā
avalokiteśvara ārya gati amṛta siddha siddhi sarva bhaya mahā mahat kāruṇika mahākāruṇika
bodhisattva sattva mahāsattva tad yathā budh bhū han phaṭ arhat""".split()


def main(src: str, dest: str = "tests/fixtures/mw_subset.txt") -> None:
    want = set(WORDS)
    out, record = [], []
    for line in open(src, encoding="utf-8"):
        if line.startswith("<L>"):
            record = [line]
        elif line.startswith("<LEND>"):
            k1 = record[0].split("<k1>")[1].split("<")[0]
            if slp1_to_iast(k1) in want:
                out.extend(record + [line])
            record = []
        elif record:
            record.append(line)
    Path(dest).write_text("".join(out), encoding="utf-8")
    print(f"{dest}: {sum(1 for l in out if l.startswith('<L>'))} 筆")


if __name__ == "__main__":
    main(*sys.argv[1:])
