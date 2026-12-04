# CBETA API 實測紀錄

實測日期：2026-12-04。實測地點：使用者的電腦（雲端開發環境連不到 cbdata.dila.edu.tw，但可以連到 GitHub 上的 CBETA XML）。

| 端點 | 參數 | 結果 |
|---|---|---|
| `GET /stable/search` | `q`, `rows`, `start` | 可用。回傳 `num_found` 與 `results[]`，每筆含 `work`（如 T0251）、`juan`、`title`、`byline`、`creators`、`time_dynasty`、`file`、`term_hits`。 |
| `GET /stable/search/kwic` | `q`, **`work`（必填）**, `juan`, `around` | 可用。回傳 `results[]`，每筆含 `vol`、`lb`（行號，如 0848c21）、`kwic`（上下文）。不帶 `work` 會回 `缺少必要參數： work 佛典編號`。 |
| `GET /stable/works` | `work` | 可用。回傳經名、譯者、朝代、冊別 `vol`、卷數、`cjk_chars`。 |
| `GET /stable/juans` | `work`, `juan`, `work_info=1` | 可用。`results[0]` 是整卷 HTML：行號在 `span.lb`（id 如 `T08n0251_p0848a01`），正文在 `span.t`，標點在 `span.pc`。 |

## 重要發現

1. **檢索會忽略夾注**：搜尋「麼抳鉢訥銘」可以命中原文「麼抳鉢訥銘(二合)」。所以搜尋時直接用不含夾注的字串即可。
2. **KWIC 上下文保留夾注**：T1050 卷 4 的結果是 `唵(引)麼抳鉢訥銘(二合引)吽(引)`，可以直接拿到 `(引)`、`(二合引)` 等註記。
3. **驗收案例需修正**：CLAUDE.md 第 8 節寫心經咒為「揭帝揭帝 般羅揭帝 般羅僧揭帝 菩提僧莎訶」，但 T0251 實際原文（T08, p. 848c21）是「揭帝　揭帝　般羅揭帝　般羅僧揭帝　菩提　莎婆訶」，沒有「僧」字，結尾是「莎婆訶」。
4. 搜尋「揭帝揭帝」共 6 筆，包含 T0901 陀羅尼集經卷 3、X0526、T0251 等。

## 備援來源

- `https://raw.githubusercontent.com/cbeta-org/xml-p5/master/T/T08/T08n0251.xml`：雲端環境可連線，可作為測試資料與備援。
- 網頁 `cbetaonline.dila.edu.tw`：雲端環境無法連線，尚未實測。
