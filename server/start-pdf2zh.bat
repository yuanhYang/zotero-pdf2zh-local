@echo off
chcp 65001 >nul
title Zotero PDF2zh Server

setlocal EnableExtensions
cd /d "%~dp0"

rem ══════════════════════════════════════════════════════════════════════
rem  Zotero PDF2zh Server — 一键启动
rem
rem  双击即可运行。首次会预热 babeldoc 资源（约 336 MB），之后为秒级。
rem  clitranslator 无需任何额外配置：server.py 会自动定位技能目录。
rem ══════════════════════════════════════════════════════════════════════

set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"

set "PY_VENV=venv\Scripts\python.exe"
set "PY_NEXT=zotero-pdf2zh-next-venv\Scripts\python.exe"
set "PORT=8890"

rem ── 代理 ───────────────────────────────────────────────────────────────
rem 国内直连 HuggingFace / GitHub 通常不可用，这里默认走本机代理。
rem 若你的代理端口不是 7897，改下面这一行即可；设为空则完全不用代理。
set "PROXY=http://127.0.0.1:7897"

if defined PROXY (
    set "HTTP_PROXY=%PROXY%"
    set "HTTPS_PROXY=%PROXY%"
    set "http_proxy=%PROXY%"
    set "https_proxy=%PROXY%"
    set "ALL_PROXY=%PROXY%"
)
rem 关键：http:// 里的 [::1] 会让 httpx 抛 InvalidURL("Invalid port: ':1]'")，
rem babeldoc 预热即失败。这里只保留不含方括号的本地地址。
set "NO_PROXY=localhost,127.0.0.1,::1"
set "no_proxy=localhost,127.0.0.1,::1"

rem ── 前置检查 ───────────────────────────────────────────────────────────
if not exist "%PY_VENV%" (
    echo [错误] 未找到 venv: %~dp0%PY_VENV%
    echo.
    echo 首次创建：
    echo     uv venv venv --python 3.12
    echo     uv pip install --python venv\Scripts\python.exe -r requirements.txt
    echo.
    echo 或运行 start-pdf2zh-menu.bat 选择 uv 模式。
    echo.
    pause
    exit /b 1
)

rem 已在运行则直接退出，避免起第二个实例。
set "RUNNING="
for /f "tokens=*" %%A in ('netstat -ano ^| findstr /c:":%PORT%" ^| findstr /c:"LISTENING"') do set "RUNNING=1"
if defined RUNNING (
    echo 服务已在运行: http://127.0.0.1:%PORT%
    echo 从 Zotero 右键翻译即可，无需重复启动。
    echo.
    timeout /t 5 >nul
    exit /b 0
)

echo ══════════════════════════════════════════════════════════════════════
echo   Zotero PDF2zh Server
echo   地址 http://127.0.0.1:%PORT%
echo   代理 %PROXY%
echo ══════════════════════════════════════════════════════════════════════
echo.

rem ── 预热资源 ───────────────────────────────────────────────────────────
rem babeldoc 的字体、cmap、tiktoken、版面模型约 336 MB，缓存在
rem %USERPROFILE%\.cache\babeldoc。已缓存时这一步约 1 秒。
echo 检查翻译资源...
"%PY_VENV%" prefetch_assets.py --quiet
if errorlevel 1 (
    echo [提示] 资源预热失败，首次翻译时会自行下载，可能较慢。
    echo.
)

echo 启动服务...
echo.

"%PY_VENV%" server.py %*

echo.
echo 服务已停止，按任意键关闭窗口。
pause >nul
