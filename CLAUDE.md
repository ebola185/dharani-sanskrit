# 佛經咒語研究工具 — 開發指令（給 Claude Code）

> 使用方式：把這份檔案放進新專案根目錄，改名為 `CLAUDE.md`（Claude Code 會自動讀取），
> 然後對 Claude Code 說：「請依照 CLAUDE.md 從 Phase 0 開始實作，每完成一個 Phase 先停下來給我看結果。」

---

## 0. 專案目標

建立一個 **Python 命令列工具 + 本機網頁報告**，用來研究漢譯佛經中的咒語（陀羅尼、真言）。流程：

1. 從 CBETA 搜尋、抓取經文。
2. 自動找出同一咒語在不同經典、不同譯者的各個版本。
3. 把咒語切成句，並跨版本對齊比較。
4. 逐句還原成梵語（IAST 羅馬轉寫）。
5. 依梵語連音（sandhi）規則拆解連音。
6. 分析每個詞的詞性、語法形式與意義。
7. 從 IAST 轉寫成：注音符號、天城體（Devanāgarī）、悉曇體（Siddham）。

**重要原則**：第 4 步（漢字音譯 → 梵語）本質上不是一對一的確定轉換，是「學術推測」。
系統必須：(a) 保留每一步的依據；(b) 給出信心分數；(c) 允許多個候選；(d) 讓使用者人工修正並存回。
絕對不要把推測結果當成確定答案呈現。

---

## 1. 技術選型

- 語言：Python 3.11+
- 套件管理：`uv` 或 `pip` + `pyproject.toml`
- CLI：`typer`
- HTTP：`httpx`（含重試、逾時），本機快取用 `requests-cache` 或自寫 SQLite 快取
- 資料庫：SQLite（`sqlmodel` 或 `sqlite3`），存經文、咒語、版本、對齊結果、人工修正
- 轉寫：`indic-transliteration`（IAST ↔ Devanāgarī ↔ Siddham）
- 對齊：自寫 Needleman–Wunsch / 漸進式多序列對齊（或用 `parasail`、`Bio.Align`）
- 報告：Jinja2 產生單一 HTML 檔（嵌入 Noto Sans Siddham、Noto Sans Devanagari 網路字型）
- 測試：`pytest`
- 可選的 LLM 輔助：Anthropic API（環境變數 `ANTHROPIC_API_KEY`），只在規則法無法決定時使用，且輸出必須標記為「LLM 推測」

---

## 2. 專案結構

```
mantra_tool/
  pyproject.toml
  CLAUDE.md
  config/
    zhuyin_map.yaml          # IAST → 注音對照表（可由使用者修改）
    mantra_aliases.yaml      # 咒語別名表（例：大悲咒 = 千手千眼觀世音菩薩廣大圓滿無礙大悲心陀羅尼）
    transcription_notes.yaml # 音譯註記規則（二合、引、半音…）
  data/
    cache/                   # HTTP 快取
    lexicon/                 # 梵語字典資料
    phonology/               # 中古漢語讀音表、漢字→梵音對照表
    mantra.db                # SQLite
  src/mantra/
    cbeta/        client.py, parser.py        # 第 1 步
    variants/     finder.py, normalize.py     # 第 2 步
    segment/      splitter.py, aligner.py     # 第 3 步
    reconstruct/  phonetic.py, candidates.py  # 第 4 步
    sandhi/       rules.py, splitter.py       # 第 5 步
    morphology/   analyzer.py, lexicon.py     # 第 6 步
    script/       zhuyin.py, devanagari.py, siddham.py  # 第 7 步
    report/       html.py, templates/
    cli.py
  tests/
```

---

## 3. 各模組規格

### 3.1 CBETA 搜尋與抓取（`cbeta/`）

- 來源優先順序：
  1. CBETA 官方 API（`https://cbdata.dila.edu.tw/stable/`，常見端點如 `/search`、`/search/kwic`、`/works`、`/juans`）。**實作前請先實際呼叫確認端點與回傳格式**，若已變動，以實測為準並更新本文件。
  2. 備援：CBETA 在 GitHub 公開的 TEI P5 XML 原始檔（`cbeta-org/xml-p5`），可整批 clone 下來本機搜尋。
  3. 最後手段：解析 `https://cbetaonline.dila.edu.tw/zh-tw/` 的網頁。
- 功能：
  - `search(keyword)` → 回傳經號（如 `T0251`）、經名、卷、行號、上下文。
  - `fetch(work, juan)` → 取得整卷原文。
- **必須保留夾注（小字註）**：咒語中的 `(引)`、`(二合)`、`(一)`、`(半音)` 等註記，是還原梵音的關鍵資訊。解析 XML 時把 `<note>`、`<lb>`、`<g>`（缺字）都保留成結構化欄位，不要丟棄。
- 缺字（`<g ref=…>`）要轉成 CBETA 組字式或 Unicode，並保留原始代碼。
- 禮貌抓取：每秒最多 1 次請求、全部走本機快取、User-Agent 註明工具名稱。
- 授權：CBETA 內容採 CC BY-NC-SA，報告中要附出處（經號、冊、頁、欄、行）。

### 3.2 自動搜尋同一咒語的各版本（`variants/`）

輸入可以是：咒語名稱、一段咒文、或一個 CBETA 位置。

1. **別名擴展**：查 `mantra_aliases.yaml`，把俗名展開成正式經題與各種異名再搜尋。
2. **特徵片段搜尋**：從咒文取出 3–5 字的特徵 n-gram（避開「唵」「娑婆訶」「薩婆」這類太常見的字），分別搜尋，收集命中位置。
3. **音韻正規化**：同一個梵音常用不同漢字（如 莎訶 / 娑婆訶 / 薩婆訶 / 娑嚩賀）。
   建立「漢字 → 音類代碼」表（依中古漢語聲母、韻母簡化），比對時用音類序列而不是字形序列，才能找到換字的版本。
4. **相似度評分**：音類序列的編輯距離 + 共同 n-gram 比例，超過門檻者列為候選版本。
5. 輸出候選清單（經號、譯者、朝代、相似度），讓使用者勾選確認後才進入下一步。

### 3.3 分段與版本比較（`segment/`）

- **分句依據**（依優先順序）：
  1. 原文的句數夾注：`(一)`、`(二)`…，或「一」「二」小字。
  2. 標點符號。
  3. 若都沒有，用常見咒語結構詞做切點（如 南無…、唵、怛姪他/怛你也他、娑婆訶），再以音節數平衡。
- **對齊**：以音類序列做多序列對齊（先兩兩 Needleman–Wunsch，再漸進式合併）。
- **輸出**：一個表格，列 = 句子，欄 = 各版本，差異處標色（換字、增字、缺字、順序不同）。
- 使用者可手動調整切點，調整結果存進資料庫。

### 3.4 逐句還原梵語 IAST（`reconstruct/`）

採「規則為主、字典驗證、LLM 補充」三層：

1. **音節轉換**：建立 `漢字 → 梵語音節候選` 對照表（`data/phonology/`），依據中古漢語音值與佛典音譯慣例（例：揭 → ga/gha、帝 → te、娑 → sa、婆 → ba/va/bha、訶 → hā）。每個對應附出處或規則說明。
2. **套用夾注規則**（`transcription_notes.yaml`）：
   - `二合`：兩字合成一個複輔音音節（例：薩嚩(二合) → sva）。
   - `引`：前一音節為長音（a → ā）。
   - `半音`：只取聲母或尾音。
   - 鼻音、入聲字尾可轉為 -ṃ、-t、-k、-p 等。
3. **產生候選**：每句產生多個 IAST 候選，用梵語字典（3.6）檢查哪些能拆成真實的詞，給分排序。
4. **已知對照優先**：若某咒語已有可靠的梵本或學界公認還原（例如保存在大正藏中的悉曇本、已公開的學術對照），存在 `data/reference/`，優先採用並標示出處。
5. **LLM 補充（可選）**：規則法分數過低時，把漢字原文、夾注、各版本對齊結果一起送給 LLM，要求回傳 JSON 格式的候選與理由，結果標記為 `source: llm`。
6. 每句輸出：`{ hanzi, notes, iast_candidates: [{text, score, source, rationale}] }`。

### 3.5 拆解連音 sandhi（`sandhi/`）

- 實作常見規則的**反向拆解**：
  - 母音連音：a/ā + a/ā → ā；a + i → e；a + u → o；a + e → ai；i + 母音 → y + 母音；u + 母音 → v + 母音…
  - 子音連音：-t + 有聲 → -d；-t + 鼻音 → -n；-m + 子音 → -ṃ；-s/-ḥ 的各種變化（-aḥ + 有聲 → -o 等）。
  - 內部連音：n → ṇ、s → ṣ 的反向還原。
- 方法：對一段 IAST，列舉所有可能切點 + 反向規則，用字典過濾，選出最合理的拆分（可給前 3 名）。
- 可選外部驗證：Sanskrit Heritage Platform 的線上斷詞（Gérard Huet），或 `sanskrit_parser` 套件；若使用，需快取並註明。
- 輸出：`sandhi_text`（原式）→ `split: ["pāra", "saṃ", "gate"]` 並附套用的規則。

### 3.6 詞性與意義分析（`morphology/`）

- 字典來源：Cologne Digital Sanskrit Dictionaries（Monier-Williams 等，可下載）、DCS（Digital Corpus of Sanskrit）詞形資料。下載後轉成本機 SQLite。
- 每個詞輸出：
  - 詞幹（stem / root √）
  - 詞性（名詞、形容詞、動詞、不變詞、感嘆詞／種子字）
  - 屈折：格（8 格）、數（單／雙／複）、性（陽／中／陰），或動詞的人稱、時態、語氣
  - 英文字義（字典原文）＋ 中文簡釋
- **咒語特殊詞類**：`oṃ`、`hūṃ`、`svāhā`、`phaṭ`、`hrīḥ` 等種子字與咒語套語，另設一張表，標示為「咒語用語」並附傳統解釋，不要硬套一般詞法。
- 呼格（vocative）在咒語中很常見（如 gate 可能是呼格或處格），要列出所有可能的解析並說明。

### 3.7 轉寫：注音、天城體、悉曇體（`script/`）

- **天城體**：`indic-transliteration`，IAST → Devanagari。
- **悉曇體**：IAST → Unicode Siddham 區段（U+11580–U+115FF）。HTML 報告要嵌入 Noto Sans Siddham 字型，否則多數電腦無法顯示。
- **注音**：沒有官方標準，用 `config/zhuyin_map.yaml` 定義，使用者可自行修改。預設建議：

| IAST | 注音 | 備註 |
|---|---|---|
| a / ā | ㄚ / ㄚˉ | 長音加 ˉ |
| i / ī | ㄧ / ㄧˉ | |
| u / ū | ㄨ / ㄨˉ | |
| e / o | ㄝ / ㄛ | 梵語 e、o 本為長音 |
| ai / au | ㄞ / ㄠ | |
| ṛ | ㄖ˞ | |
| k / kh / g / gh | ㄍ / ㄎ / ㆣ / ㆣʰ | ㆣ 為注音擴充字母（有聲 g） |
| c / ch / j / jh | ㄐ / ㄑ / ㆢ / ㆢʰ | |
| ṭ ṭh ḍ ḍh ṇ | 同 t 組，加底點標記 | 捲舌音 |
| t / th / d / dh / n | ㄉ / ㄊ / ㄉ̬ / ㄉ̬ʰ / ㄋ | 注音無有聲 d，以 ̬ 標記 |
| p / ph / b / bh / m | ㄅ / ㄆ / ㆠ / ㆠʰ / ㄇ | ㆠ 為注音擴充字母（有聲 b） |
| y / r / l / v | ㄧ / ㄖ / ㄌ / ㄨ | |
| ś / ṣ / s / h | ㄒ / ㄕ / ㄙ / ㄏ | |
| ṃ / ḥ | ㄥ（或依後音變 ㄇ/ㄋ）/ ㄏ | |

  輸出時以音節為單位、音節間用空格分開。

---

## 4. 資料模型（SQLite）

- `works`：經號、經名、譯者、朝代、冊頁
- `mantras`：咒語 ID、標準名稱、別名
- `versions`：版本 ID、mantra_id、work、位置、原文（含夾注 JSON）
- `segments`：版本 ID、句序、漢字、夾注、對齊欄位
- `reconstructions`：segment_id、IAST、分數、來源（rule / reference / llm / human）、理由
- `analyses`：reconstruction_id、詞、詞幹、詞性、屈折、字義、sandhi 規則
- `human_edits`：所有人工修正（不覆蓋原始推測，另存一筆）

---

## 5. CLI 介面

```
mantra search "揭帝揭帝"                 # 在 CBETA 搜尋
mantra fetch T0251 --juan 1              # 抓取經文
mantra find-variants "大悲咒"            # 找出各版本，互動式勾選
mantra align <mantra_id>                 # 分句＋跨版本對齊
mantra reconstruct <mantra_id>           # 還原 IAST + sandhi + 詞法分析
mantra transliterate "gate gate pāragate" --to zhuyin,deva,siddham
mantra report <mantra_id> -o report.html # 產生完整報告
mantra edit <segment_id> --iast "..."    # 人工修正
```

---

## 6. 報告格式（HTML）

每個咒語一份報告，每句一個區塊：

```
第 3 句
 版本對照：T0251 般羅揭帝 | T0252 波羅羯諦 | T0253 …（差異標色）
 夾注：(引)
 IAST：pāragate   （信心 0.92，來源：reference）
 Sandhi：pāra + gate
 詞法：pāra（中性名詞／副詞，彼岸）+ gate（√gam 過去分詞 gata，陰性單數呼格 或 處格）
 注音：ㄅㄚˉ ㄖㄚ ㆣㄚ ㄉㄝ
 天城體：पारगते
 悉曇體：𑖢𑖯𑖨𑖐𑖝𑖸
 出處：CBETA T08, no. 251, p. 848c
```

頁首放整體摘要與所有版本清單，頁尾放參考資料與 CBETA 授權聲明。

---

## 7. 開發階段（請依序進行，每階段結束先停下讓我確認）

- **Phase 0**：建立專案骨架、`pyproject.toml`、測試框架；實測 CBETA API 並記錄端點。
- **Phase 1**：`cbeta/` 搜尋與抓取（含夾注保留、快取）。
- **Phase 2**：`script/` 轉寫模組（最容易驗證，先做）。
- **Phase 3**：`segment/` 分句與 `variants/` 版本搜尋、對齊。
- **Phase 4**：`morphology/` 字典匯入與 `sandhi/` 拆解。
- **Phase 5**：`reconstruct/` 漢字→梵語還原（規則＋參考＋LLM）。
- **Phase 6**：HTML 報告與人工修正流程。

---

## 8. 驗收測試案例

1. **般若心經咒**（T0251）：揭帝揭帝 般羅揭帝 般羅僧揭帝 菩提僧莎訶
   → 預期 `gate gate pāragate pārasaṃgate bodhi svāhā`；sandhi：pārasaṃgate = pāra + saṃ + gate。
   → 應能找到 T0250、T0252、T0253、T0254、T0255、T0257 等其他心經譯本的咒語版本。
2. **六字大明咒**：唵嘛呢叭咪吽 / 唵麼抳鉢訥銘(二合)吽 → `oṃ maṇipadme hūṃ`，並測試 `(二合)` 規則。
3. **往生咒**（T0368 拔一切業障根本得生淨土神咒）：測試多句咒語的分句與 namo / tadyathā 結構。
4. **大悲咒**：測試別名展開，並找出 T1060、T1064 等不同版本後對齊。
5. 轉寫單元測試：每個 IAST 字母都要有注音、天城體、悉曇體的對應測試。

---

## 9. 注意事項

- 不確定的地方一律保留多個候選並標示信心，不要只給一個答案。
- 所有外部資料（CBETA、字典、Heritage）都要快取並記錄出處與授權。
- 程式碼註解與報告介面使用繁體中文；梵語一律用 IAST（含變音符號），不要用 ASCII 近似（如 Harvard-Kyoto）作為主要格式。
- 若某步驟需要的外部資源無法取得，先停下來告訴我，不要自行捏造資料。
