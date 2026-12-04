# 佛經咒語梵語還原平台

從 [CBETA](https://cbetaonline.dila.edu.tw/zh-tw/) 搜尋、抓取佛經中的咒語，自動找出同一咒語的各個漢譯版本並逐句對齊，
再還原成梵語（IAST），附拆連音、詞性、意義，以及天城體、悉曇體、注音轉寫。

## 快速開始

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
# 打開 http://127.0.0.1:8000
```

測試：`pytest`（不需連網，CBETA 以假資料模擬）。

## 流程與模組

| 步驟 | 模組 | 狀態 |
|---|---|---|
| 1. 搜尋、抓取經文 | `app/cbeta.py`、`app/search.py` | 自動。經名相符的列最前面；全文結果可依部類篩選、依經合併，並標出每卷有幾部咒（預設隱藏沒有咒文的卷）。回應快取在 `.cache/cbeta/` |
| 2. 找同一咒語的各版本 | `app/variants.py` | 自動。挑少見咒句當探針全文搜尋，並用經名核心（如「大悲心陀羅尼」）搜經名，再以音類相似度選出最像的咒；也可加經題關鍵字或手動經號 |
| 3. 分段、跨版本比對 | `app/extract.py`、`app/align.py` | 自動分段：夾註序號、標點、全形空格、解說夾註都當句界；沒有句界的長句再依「娑婆訶之後、南無／唵之前、-āya 語尾之後」補切。網頁上可手動切開／合併，或用文字模式一行一句。對齊用「漢字→梵語聲母類」音類表加動態規劃，允許多句對多句 |
| 4. 還原 IAST | `app/restore.py` | 有校訂資料就用校訂；否則用音譯字表自動產生初稿（處理不空系「二合」「引」音註），標為低信心 |
| 5. 拆連音 | `data/curated/*.json` | 目前為人工標註 |
| 6. 詞性、意義 | `data/curated/*.json` | 目前為人工標註 |
| 7. 天城體、悉曇體、注音 | `app/translit.py` | 自動。注音規則為草案，集中在 `ZHUYIN_CONSONANTS`、`ZHUYIN_VOWELS` |

## API

- `GET /api/search?q=&category=&page=` 經名＋全文搜尋（含部類統計、各卷咒數）
- `POST /api/segment` `{"text": "..."}` 把貼上的咒文分段
- `GET /api/dharanis?work=T1060&juan=1` 抽出某卷所有咒
- `GET /api/variants?work=T1060&juan=1&index=0[&title_query=][&extra=F1050,T1064:1]` 找其他版本
- `POST /api/variants` 同上，但可帶手動分段 `{"base": {"work","juan","index","segments": [...]}}`
- `POST /api/compare` `{"base": {"work","juan","index","segments"?}, "others": [...]}` 逐句對齊並還原；`segments` 有值時取代自動分段
- `GET /api/curated`、`GET /api/curated/{id}` 校訂咒本
- `GET /api/translit?iast=` 轉寫

## 校訂資料格式

`data/curated/<id>.json`，每句：

```json
{"n": 1, "zh": "南無喝囉怛那哆囉夜㖿", "iast": "namo ratnatrayāya",
 "words": [{"form": "namas", "grammar": "中性名詞·主格單數（連音 -as→-o）", "meaning": "敬禮"}],
 "confidence": 3, "note": ""}
```

目前收錄：大悲心陀羅尼（T1060，82 句，以 T1064、F1064、F1050 對照）。

## 下一步

- 自動拆連音、詞形分析：接 Vidyut 或 Sanskrit Heritage 等分析器
- 詞典：接 Monier-Williams（Cologne CDSL）帶出詞義候選
- 擴充音譯字表，並用多版本投票提高自動還原的準確度
- 校訂介面：在網頁上直接修改並存回校訂資料
