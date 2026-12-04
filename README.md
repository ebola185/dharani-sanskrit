# 佛經咒語研究工具（mantra-tool）

Python 命令列工具＋本機 HTML 報告，用來研究漢譯佛經中的咒語：從 CBETA 找經文、比對各版本、還原梵語（IAST）、拆解連音、分析詞法，並轉寫成注音、天城體、悉曇體。完整規格見 [CLAUDE.md](CLAUDE.md)。

> 還原出來的梵語是「學術推測」，報告會附上依據、信心分數與多個候選，不是確定答案。

## 目前進度

- [x] Phase 0：專案骨架、測試框架、CBETA API 實測（[紀錄](docs/cbeta_api.md)）
- [ ] Phase 1：CBETA 搜尋與抓取
- [ ] Phase 2：轉寫（注音／天城體／悉曇體）
- [ ] Phase 3：分句、版本搜尋、對齊
- [ ] Phase 4：字典與連音拆解
- [ ] Phase 5：漢字→梵語還原
- [ ] Phase 6：HTML 報告與人工修正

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

## 測試

```powershell
pytest              # 離線測試
pytest -m network   # 需要連線 CBETA 的測試
```

## 授權與出處

CBETA 經文採 CC BY-NC-SA 3.0 TW 授權；報告會標示經號、冊、頁、欄、行。
