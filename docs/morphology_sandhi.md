# Phase 4：字典、詞法分析、連音拆解

## 資料來源（實測 2026-12）

| 來源 | 狀態 | 用法 |
|---|---|---|
| Monier-Williams（csl-orig `v02/mw/mw.txt`，raw.githubusercontent.com） | ✓ 可下載，約 50 MB | `mantra setup-lexicon` 轉成 `data/lexicon/mw.sqlite`（約 22 萬筆） |
| MW 屈折表（MWinflect） | ✗ 找不到可下載的路徑 | 改用內建詞尾規則表 |
| DCS 詞形資料 | ✗ 連不上 | 未使用 |
| Sanskrit Heritage Platform（INRIA） | ✗ 連不上 | 未使用；之後若能連線可加為外部驗證 |

## mw.txt 用到的欄位

- `<k1>` 詞目（SLP1）→ 轉成 IAST 存為 `iast`。
- `<k2>` 帶重音與構詞記號的詞目：`-`、`—` 是複合詞／字首的分界（`sa/M-gata` → saṃ + gata）。用來細分 saṃgate → saṃ + gate。
- `<info lex="m:f#A:n">` 性別（`f#A` 表陰性詞幹作 -ā）；沒有此欄時，從字義開頭的 `mfn.`、`m.` 等判斷。
- `<info verb="genuineroot" cp="1P,10Ā">` 詞根與類別。詞根條目中 `<ab>cl.</ab> 1. … <s>harati</s>` 的現在式第三人稱單數另建索引表 `verb_forms`（約 9,600 筆）。

## 詞法分析（`src/mantra/morphology/analyzer.py`）

順序：咒語用語表 → 字首 → 不變詞 → 名詞／形容詞（詞尾反推＋MW 驗證詞幹與性別）→ 動詞（由 MW 現在式推出命令式等）→ 複合詞前段。
同一詞幹的各種性別、格、數合併成一筆。過去被動分詞的詞根用常見對照表（gata → √gam 等）。
信心分數只用來排序：有單數解析、有中文簡釋、是分詞的略加分；連音還原過的略扣分。

## 連音拆解（`src/mantra/sandhi/`）

- `rules.py`：反向規則表（母音合併、guṇa、vṛddhi、半元音化、visarga、子音同化、鼻音同化、avagraha）。
- `splitter.py`：動態規劃枚舉切點＋規則，每個還原出的詞交給詞法分析器打分；字典查不到的片段允許但不加分；每多一詞扣分。取前 3 名。
- 細分：依 MW `k2` 把複合詞與字首拆開（構詞後綴 -vat、-mat 等不拆）。
- 咒語疊用（huru huru）另有規則。

## 已知限制

- 詞尾表涵蓋常見的 a/ā/i/ī/u/ū/ṛ/an/in/as/vat/mat/at 詞幹，不含代名詞、數詞及少見的不規則變化。
- 動詞只涵蓋 MW 有列出現在式的詞根，以及少數咒語常見的不規則命令式（kuru、jahi、dehi…）。
- MW 不一定標出複合詞結構（如 amṛtodbhava），這時細分靠連音拆解的第 2、3 名候選。
