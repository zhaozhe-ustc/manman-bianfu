@echo off
setlocal
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
python -X utf8 "v5_tool\app.py" %*
if errorlevel 1 pause
