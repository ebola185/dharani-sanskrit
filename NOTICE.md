# 資料來源與授權

| 資料 | 來源 | 授權 | 用途 |
|---|---|---|---|
| 經文 | CBETA 中華電子佛典協會（API 與 [cbeta-org/xml-p5](https://github.com/cbeta-org/xml-p5)） | CC BY-NC-SA 3.0 TW | 搜尋、抓取經文；`tests/fixtures/` 的測試資料 |
| 《廣韻》音韻地位 `data/phonology/guangyun.tsv` | [nk2028/qieyun-data](https://github.com/nk2028/qieyun-data) `韻書/廣韻.csv` | CC0 1.0 | 漢字 → 中古音類 |
| 偏旁拆解 `data/phonology/phonetic_components.tsv` | [cjkvi/cjkvi-ids](https://github.com/cjkvi/cjkvi-ids) `ids.txt`（源自 CHISE 計畫） | GPLv2 | 找出「口、亻、扌」加聲旁的音譯用字 |
| 字型（HTML 報告） | Google Fonts：Noto Sans Siddham、Noto Sans Devanagari | SIL OFL 1.1 | 顯示悉曇體、天城體 |

`data/phonology/` 的兩個檔案由 `python scripts/build_phonology.py` 重新產生。
