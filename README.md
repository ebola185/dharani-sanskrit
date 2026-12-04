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
| 1. 搜尋、抓取經文 | `app/cbeta.py` | 自動。使用 CBETA 開放 API（`cbdata.dila.edu.tw/stable`），回應快取在 `.cache/cbeta/` |
| 2. 找同一咒語的各版本 | `app/variants.py` | 自動。挑少見咒句當探針全文搜尋，再以音類相似度選出最像的咒；可加經題關鍵字或手動經號（不同譯者用字差太多時） |
| 3. 分段、跨版本比對 | `app/extract.py`、`app/align.py` | 自動。CBETA 以 `p.dharani` 與夾註序號標記咒文；對齊用「漢字→梵語聲母類」音類表加動態規劃，允許多句對多句 |
| 4. 還原 IAST | `app/restore.py` | 有校訂資料就用校訂；否則用音譯字表自動產生初稿（處理不空系「二合」「引」音註），標為低信心 |
| 5. 拆連音 | `data/curated/*.json` | 目前為人工標註 |
| 6. 詞性、意義 | `data/curated/*.json` | 目前為人工標註 |
| 7. 天城體、悉曇體、注音 | `app/translit.py` | 自動。注音規則為草案，集中在 `ZHUYIN_CONSONANTS`、`ZHUYIN_VOWELS` |

## API

- `GET /api/search?q=` 全文搜尋
- `GET /api/dharanis?work=T1060&juan=1` 抽出某卷所有咒
- `GET /api/variants?work=T1060&juan=1&index=0[&title_query=][&extra=F1050,T1064:1]` 找其他版本
- `POST /api/compare` `{"base": {"work","juan","index"}, "others": [...]}` 逐句對齊並還原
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
