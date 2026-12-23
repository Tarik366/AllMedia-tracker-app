@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "PY_CMD="
set "PYW_CMD="

python -c "import sys" >nul 2>&1
if not errorlevel 1 goto :found_python

py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 goto :found_pylauncher

echo HATA: Python 3 bulunamadi. Lutfen python.org uzerinden Python 3.10+ kurun.
pause
exit /b 1

:found_python
set "PY_CMD=python"
pythonw -c "import sys" >nul 2>&1
if not errorlevel 1 set "PYW_CMD=pythonw"
goto :ensure_webview

:found_pylauncher
set "PY_CMD=py -3"
pyw -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PYW_CMD=pyw -3"
goto :ensure_webview

:ensure_webview
%PY_CMD% -c "import webview" >nul 2>&1
if not errorlevel 1 goto :launch_app
echo Masaustu uygulama penceresi icin pywebview paketi kuruluyor (tek seferlik)...
%PY_CMD% -m pip install -r "%~dp0requirements-widget.txt"

:launch_app
if defined PYW_CMD (
    start "" %PYW_CMD% "%~dp0app.py" --mode app
) else (
    start "" %PY_CMD% "%~dp0app.py" --mode app
)
