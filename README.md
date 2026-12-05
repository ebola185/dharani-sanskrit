# 佛經咒語研究工具（mantra-tool）

Python 命令列工具＋本機 HTML 報告，用來研究漢譯佛經中的咒語：從 CBETA 找經文、比對各版本、還原梵語（IAST）、拆解連音、分析詞法，並轉寫成注音、天城體、悉曇體。完整規格見 [CLAUDE.md](CLAUDE.md)。

> 還原出來的梵語是「學術推測」，報告會附上依據、信心分數與多個候選，不是確定答案。

## 目前進度

- [x] Phase 0：專案骨架、測試框架、CBETA API 實測（[紀錄](docs/cbeta_api.md)）
- [x] Phase 1：CBETA 搜尋與抓取（夾注、缺字、行號、校勘都保留；有快取）
- [x] Phase 2：轉寫（音節／注音／天城體／悉曇體）
- [x] Phase 3：分句、版本搜尋、對齊
- [x] Phase 4：字典與連音拆解（Monier-Williams；詞法分析、連音反向拆解）
- [x] Phase 5：漢字→梵語還原（規則＋已知對照＋可選 LLM）
- [x] Phase 6：HTML 報告與人工修正
- [x] 圖形介面（`mantra gui`，用瀏覽器操作）

## 最簡單的用法：圖形介面（Windows）

1. 安裝 Python 3.11 以上（安裝時勾選「Add python.exe to PATH」）。
2. 下載並解壓縮本專案。
3. 點兩下資料夾裡的 **`啟動咒語工具.bat`**。第一次會自動安裝（約 1–3 分鐘），之後瀏覽器會自動打開操作畫面。
4. 使用期間保持黑色視窗開著；要結束時關閉它。

操作畫面只在自己電腦上（`http://127.0.0.1:8765`），其他人連不進來。畫面上可以：找新咒語並勾選版本、
一鍵分句對齊與還原、逐句檢查並用按鈕採用其他候選或輸入修正（有 IAST 特殊字母按鈕）、調整分句、
開啟或下載完整報告、下載 Excel 對照表、請 Claude 逐句解說（詞分本、連音、詞法、梵漢對音，標示為 LLM 推測）、
使用轉寫與詞法等小工具、選擇注音寫法（擴充字母或濁音點 ﾞ ~ .）、安裝字典與測試 CBETA 連線。

命令列也可以開：`mantra gui`（`--port` 改埠號、`--no-browser` 不自動開瀏覽器）。下面是命令列的完整用法。

## 在 Windows 上安裝（PowerShell）

1. 安裝 Python 3.11 以上：<https://www.python.org/downloads/>（安裝時勾選「Add python.exe to PATH」）。
2. 下載本專案：在 GitHub 頁面按綠色「Code」→「Download ZIP」，解壓縮。
3. 在解壓後的資料夾裡，按住 Shift 點右鍵 →「在終端機中開啟」，依序輸入：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
mantra check-cbeta
```

若 `Activate.ps1` 出現「無法載入，因為這個系統上已停用指令碼執行」，先執行一次：

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

`mantra check-cbeta` 全部打 ✓ 代表你的電腦可以連到 CBETA。

## 使用方式

```powershell
mantra search "揭帝揭帝"                 # 搜尋（會忽略夾注），列出經號、卷、行號、上下文
mantra search "麼抳鉢訥銘" --rows 5
mantra fetch T0251 --juan 1 --dharani    # 只看這一卷的咒語段落與校勘註
mantra fetch T1050 --juan 4              # 整卷，夾注以 (引)、(二合) 表示
mantra fetch T1064 --json T1064.json     # 另存完整結構化資料
mantra transliterate "gate gate pāragate" # 音節、注音、天城體、悉曇體
mantra transliterate "oṃ maṇipadme hūṃ" --to zhuyin,deva
```

### 找版本、分句、對齊（Phase 3）

```powershell
mantra find-variants 心經咒              # 用別名（見 config/mantra_aliases.yaml）
mantra find-variants T1050:4:0062c24     # 用 CBETA 位置（經號:卷:行號）
mantra find-variants "唵(引)麼抳鉢訥銘(二合)吽(引)"   # 直接貼咒文
mantra mantras                           # 列出已存的咒語與版本編號
mantra align 1                           # 逐句對照（終端機有顏色）
mantra align 1 --html 心經咒對照.html     # 另存 HTML 對照表
mantra resplit 3                         # 看版本 3 目前的分句
mantra resplit 3 "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提莎婆訶"   # 手動改分句
mantra pick 1 3,4,7                      # 重新選擇要比較的版本
```

### 詞法分析與連音拆解（Phase 4）

第一次使用前，先安裝字典（會下載約 50 MB 的 Monier-Williams 梵英字典，建成本機資料庫，只需做一次）：

```powershell
mantra setup-lexicon
mantra analyze gate bodhi svāhā          # 詞幹、詞性、格／數／性或動詞形式、字義（列出所有可能）
mantra analyze hara --top 8
mantra sandhi "pārasaṃgate"              # 拆連音：前 3 名＋套用的規則
mantra sandhi "namoratnatrayāya oṃmaṇipadmehūṃ"
```

- 同一個詞可能有多種解析（如 gate 可以是 gata 的處格，也可以是 gatā 的呼格），全部列出並附信心分數，不擅自只留一個。
- 種子字與咒語套語（oṃ、hūṃ、svāhā、phaṭ、namo、tadyathā…）查 `config/mantra_words.yaml`，依傳統解釋，不硬套一般詞法。
- 中文簡釋在 `config/zh_glosses.yaml`，可以自行增補；英文字義一律是 Monier-Williams 原文。
- 字典查不到的片段（如 huru huru）會標示「字典查不到」，可能是非梵語的咒語音節。

### 漢字 → 梵語還原（Phase 5）

```powershell
mantra reconstruct 2                     # 還原咒語 #2 的每一句（先 find-variants，建議先 align）
mantra reconstruct 2 -v                  # 列出每個字的音節依據
mantra reconstruct 2 --rules-only        # 不用已知對照，只看規則法
mantra reconstruct --text "揭帝揭帝|般羅揭帝|般羅僧揭帝|菩提僧莎訶"   # 直接輸入漢字，| 分句
mantra reconstruct 3 --llm               # 規則法分數低的句子請 Claude 補充（需要 API 金鑰）
```

- 每句列出多個 IAST 候選，附信心分數與來源：**已知對照**（`data/reference/`，附梵本出處）、**規則**、**LLM 推測**。
- 規則法的依據：智廣《悉曇字記》（T2132）的字母對照、《廣韻》中古音推出的音值、夾注（引、二合、半音、重、輕、反切）、咒語套語（`config/mantra_words.yaml`），最後用梵語字典檢查能不能拆成真實的詞。
- 結果存進資料庫；人工修正（Phase 6）另存一筆，不會被重新推算蓋掉。
- `--llm` 需要先安裝 `pip install -e ".[llm]"`，並設定環境變數 `ANTHROPIC_API_KEY`（或用 `ant auth login` 登入）。只送出漢字原文、夾注、其他譯本對照和規則法候選。

### 報告與人工修正（Phase 6）

```powershell
mantra report 2                          # 產生「咒語名稱.html」，用瀏覽器開啟
mantra report 2 -o 心經咒報告.html
mantra edit 848                          # 看這句目前的候選（句子編號在報告每句下方）
mantra edit 848 --iast "pāragate" --note "依 Conze 1967"   # 人工修正
mantra edit 848 --undo                   # 撤銷最近一次修正
mantra rename 3 往生咒                    # 修改咒語名稱（報告標題）
```

- 報告每句一個區塊：版本對照（差異標色）、夾注、IAST（來源與信心）、其他候選、連音拆解、詞法、注音、天城體、悉曇體、CBETA 出處。
- 悉曇體、天城體字型已內嵌在 HTML 裡（約 500 KB），離線也能正確顯示；加 `--no-embed-fonts` 改用網路字型。
- 人工修正另存一筆，原本的推測都保留；報告優先採用人工修正，並在「依據」顯示你寫的理由。所有修正記錄在資料庫的 `human_edits` 表。

完整流程範例（心經咒）：

```powershell
mantra setup-lexicon                     # 只需一次
mantra find-variants 心經咒              # 找版本並勾選
mantra align 1                           # 分句＋對齊
mantra reconstruct 1                     # 還原梵語
mantra report 1                          # 產生報告
```

- `find-variants` 會列出候選版本與相似度，讓你輸入要納入的編號後才存檔。
- 換字是否「音近」依《廣韻》中古音判斷，見 `src/mantra/variants/normalize.py`；《廣韻》沒收的咒語用字可在 `config/char_variants.yaml` 補上。

- 注音沒有官方標準，對照表在 `config/zhuyin_map.yaml`，改了馬上生效。濁音以 ˬ、捲舌音以 ˳ 標記（組合式附加符號在 Windows 上會變方框）。
- 終端機通常沒有悉曇字型，悉曇體可能顯示成方框；HTML 報告會內嵌 Noto Sans Siddham。

- 抓過的資料都存在 `data/cache/`，第二次執行不必再連線；加 `--offline` 只用快取，加 `--refresh` 強制重抓。
- 連不到 CBETA API 時，`fetch` 會自動改從 GitHub 下載 CBETA 的 XML 原始檔。
- 若已把 [cbeta-org/xml-p5](https://github.com/cbeta-org/xml-p5) 整個下載到本機，可設定環境變數 `MANTRA_XML_P5_DIR` 指到那個資料夾，連不上 API 時就改用本機搜尋。

## 測試

```powershell
pytest              # 離線測試
pytest -m network   # 需要連線 CBETA 的測試
```

## 授權與出處

CBETA 經文採 CC BY-NC-SA 3.0 TW 授權；報告會標示經號、冊、頁、欄、行。
