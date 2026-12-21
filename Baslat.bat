@echo off
chcp 65001 >nul
cd /d "%~dp0"
pythonw -c "import sys" >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0app.py" --mode app
) else (
    pyw -3 -c "import sys" >nul 2>&1
    if %errorlevel%==0 (
        start "" pyw -3 "%~dp0app.py" --mode app
    ) else (
        python "%~dp0app.py" --mode app
    )
)
