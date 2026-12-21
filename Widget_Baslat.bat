@echo off
chcp 65001 >nul
cd /d "%~dp0"

python -c "import webview" >nul 2>&1
if not %errorlevel%==0 (
    echo Masaustu Widget icin pywebview paketi kuruluyor...
    python -m pip install -r "%~dp0requirements-widget.txt"
    if not %errorlevel%==0 (
        echo pywebview kurulamadi, kompakt Edge pencere yedegiyle aciliyor...
    )
)

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0widget.py"
) else (
    python "%~dp0widget.py"
)
