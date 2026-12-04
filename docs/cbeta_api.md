# CBETA API 實測紀錄

實測日期：2026-12-04。實測地點：使用者的電腦（雲端開發環境連不到 cbdata.dila.edu.tw，但可以連到 GitHub 上的 CBETA XML）。

| 端點 | 參數 | 結果 |
|---|---|---|
| `GET /stable/search` | `q`, `rows`, `start` | 可用。回傳 `num_found` 與 `results[]`，每筆含 `work`（如 T0251）、`juan`、`title`、`byline`、`creators`、`time_dynasty`、`file`、`term_hits`。 |
| `GET /stable/search/kwic` | `q`, **`work`（必填）**, `juan`, `around` | 可用。回傳 `results[]`，每筆含 `vol`、`lb`（行號，如 0848c21）、`kwic`（上下文）。不帶 `work` 會回 `缺少必要參數： work 佛典編號`。 |
| `GET /stable/search/title` | `q`, `rows` | 可用。經名檢索，回傳 `work`、`content`（經名）、`juan`（卷數）、`byline`。 |
| `GET /stable/search/similar` | `q` | 可用。相似段落（模糊）檢索，回傳 `work`、`juan`、`linehead`（如 `T08n0252_p0849b12`）。結果較雜，只當候選來源。 |
| `GET /stable/search/variants` | `q` | 可用。回傳異體字寫法，例如「揭帝」→「結帝」。尚未使用。 |
| `GET /stable/works` | `work` | 可用。回傳經名、譯者、朝代、冊別 `vol`、卷數、`cjk_chars`。 |
| `GET /stable/juans` | `work`, `juan`, `work_info=1` | 可用。`results[0]` 是整卷 HTML：行號在 `span.lb`（id 如 `T08n0251_p0848a01`），正文在 `span.t`，標點在 `span.pc`。 |

## 重要發現

1. **檢索會忽略夾注**：搜尋「麼抳鉢訥銘」可以命中原文「麼抳鉢訥銘(二合)」。所以搜尋時直接用不含夾注的字串即可。
2. **KWIC 上下文保留夾注**：T1050 卷 4 的結果是 `唵(引)麼抳鉢訥銘(二合引)吽(引)`，可以直接拿到 `(引)`、`(二合引)` 等註記。
3. **心經咒的校勘**：CLAUDE.md 第 8 節的「菩提僧莎訶」是大正藏印本的讀法。CBETA 依房山石經改為「菩提　莎婆訶」，宋、元、明本作「薩婆訶」。CBETA 校注原文：`莎婆【CB】【房山-CB】，僧莎【大】，薩婆【宋】【元】【明】`。本工具保留所有讀法，不擅自取捨。
4. 搜尋「揭帝揭帝」共 6 筆，包含 T0901 陀羅尼集經卷 3、X0526、T0251 等。

## 備援來源

- `https://raw.githubusercontent.com/cbeta-org/xml-p5/master/T/T08/T08n0251.xml`：雲端環境可連線，可作為測試資料與備援。
- 網頁 `cbetaonline.dila.edu.tw`：雲端環境無法連線，尚未實測。

## 整卷 HTML 結構（/stable/juans）

| 元素 | 意義 |
|---|---|
| `p.dharani` | 咒語段落（CBETA 已標記） |
| `small.inline-note` | 夾注；跨行時內含 `span.lb` |
| `a.noteAnchor` / `a.noteAnchor.star` / `a.noteAnchor.add` | 校勘註標／同一校勘重複出現／CBETA 新增校勘 |
| `a.gaijiAnchor` | 缺字（href 為 CB 代碼）；有 Unicode 的缺字直接以文字出現 |
| `span.pc` | CBETA 新式標點 |
| `div.lg` > `div.lg-row` > `div.lg-cell` | 偈頌 |
| `div#back div.footnote` | 卷末校勘註 |

## TEI P5 XML 結構（GitHub 備援）

| 元素 | 意義 |
|---|---|
| `<p cb:type="dharani">` | 咒語段落 |
| `<note place="inline">` | 夾注 |
| `<g ref="#CB01223">` + `<charDecl>` | 缺字，含組字式（如 `[口*耶]`）與 Unicode 對應 |
| `<lb n="0848c21" ed="T"/>` | 行號 |
| `<milestone unit="juan" n="4"/>` | 卷的起點（一個檔案含整部經的所有卷） |
| `<back>` 裡的 `<app from to><lem/><rdg wit/></app>` | **結構化校勘**：底本與宋、元、明等版本讀法，API 的 HTML 沒有這種結構 |
| `<note type="orig">` | 大正藏原註；部分附有梵文，例如 T0251：`呪文 Gate gate pāragate pārasaṃgate bodhi Svāhā.` |

兩種格式實測一致：T1064 卷 1 解析後都是 42 個咒語段落、256 個夾注。

## 實作決策

- `fetch` 預設先用 API，失敗才改用 GitHub XML。XML 版多了結構化校勘，之後版本比較（Phase 3）會優先用它。
- GitHub XML 路徑需要冊別（如 T20），由 `/works` 查得後記在 `data/cbeta_volumes.yaml`。
- 網頁 `cbetaonline.dila.edu.tw` 與 API 同屬 DILA 主機，API 連不上時網頁通常也連不上，因此不實作第 3 種來源。
