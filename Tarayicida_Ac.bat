@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Medya Gunlugu tarayici modunda baslatiliyor...
python "%~dp0app.py" --mode browser
pause
