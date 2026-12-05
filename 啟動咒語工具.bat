@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 咒語研究工具

if exist ".venv\Scripts\python.exe" goto check

echo 第一次使用：正在建立環境並安裝，約 1 到 3 分鐘，請稍候…
where py >nul 2>nul
if errorlevel 1 goto nopython
py -3 -m venv .venv
if errorlevel 1 goto fail
goto install

:check
rem 程式更新後若需要新的套件（pyproject.toml 有變），自動補裝
fc /b pyproject.toml ".venv\pyproject.installed" >nul 2>nul
if not errorlevel 1 goto run
echo 程式有更新，正在補裝需要的套件…

:install
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -e ".[llm]"
if errorlevel 1 goto fail
copy /y pyproject.toml ".venv\pyproject.installed" >nul
echo 安裝完成。

:run
echo 正在開啟咒語研究工具，瀏覽器會自動打開。
echo 使用期間請不要關閉這個視窗；要結束時再關閉它。
".venv\Scripts\mantra.exe" gui
if errorlevel 1 pause
exit /b

:nopython
echo 找不到 Python。請先安裝 Python 3.11 以上版本：
echo https://www.python.org/downloads/windows/
echo 安裝時記得勾選 Add python.exe to PATH，裝好後再點兩下這個檔案。
pause
exit /b 1

:fail
echo 安裝失敗。請把這個視窗的內容截圖給 Claude。
pause
exit /b 1
