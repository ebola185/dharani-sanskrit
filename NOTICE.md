# 資料來源與授權

| 資料 | 來源 | 授權 | 用途 |
|---|---|---|---|
| 經文 | CBETA 中華電子佛典協會（API 與 [cbeta-org/xml-p5](https://github.com/cbeta-org/xml-p5)） | CC BY-NC-SA 3.0 TW | 搜尋、抓取經文；`tests/fixtures/` 的測試資料 |
| 《廣韻》音韻地位 `data/phonology/guangyun.tsv` | [nk2028/qieyun-data](https://github.com/nk2028/qieyun-data) `韻書/廣韻.csv` | CC0 1.0 | 漢字 → 中古音類 |
| 偏旁拆解 `data/phonology/phonetic_components.tsv` | [cjkvi/cjkvi-ids](https://github.com/cjkvi/cjkvi-ids) `ids.txt`（源自 CHISE 計畫） | GPLv2 | 找出「口、亻、扌」加聲旁的音譯用字 |
| 梵英字典 `data/lexicon/mw.sqlite`（由 `mantra setup-lexicon` 下載產生，不放進 git） | Monier-Williams, *Sanskrit-English Dictionary* (1899)，[Cologne Digital Sanskrit Dictionaries](https://www.sanskrit-lexicon.uni-koeln.de)（[csl-orig](https://github.com/sanskrit-lexicon/csl-orig) `v02/mw/mw.txt`） | CC BY-NC-SA 3.0 | 詞幹、詞性、字義、動詞現在式；`tests/fixtures/mw_subset.txt` 為其片段 |
| 悉曇字母對照 `data/phonology/siddham_ziji.tsv` | 智廣《悉曇字記》T54n2132（CBETA） | CC BY-NC-SA 3.0 TW | 漢字 → 梵語音節的直接證據 |
| 已知對照 `data/reference/*.yaml` | 各檔 `sources` 欄所列梵本校訂本（例：Müller & Nanjio 1884 心經貝葉本；Vaidya 1961 Kāraṇḍavyūha） | 引用 | 優先採用的梵語原文 |
| 字型 `data/fonts/`（內嵌於 HTML 報告） | [Noto Sans Siddham](https://github.com/notofonts/siddham)、[Noto Sans Devanagari](https://github.com/notofonts/devanagari)（The Noto Project Authors） | SIL OFL 1.1（`data/fonts/OFL.txt`） | 顯示悉曇體、天城體 |

`data/phonology/` 的兩個檔案由 `python scripts/build_phonology.py` 重新產生。

未能取得而未使用的資源：DCS（Digital Corpus of Sanskrit）詞形資料、Sanskrit Heritage Platform 線上斷詞（INRIA）——開發環境連不上。目前詞尾變化改用本工具內建的規則表（`src/mantra/morphology/analyzer.py`），再以 Monier-Williams 驗證詞幹與性別。
