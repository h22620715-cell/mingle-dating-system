@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set MINGLE_OPEN_BROWSER=1
python app.py
if errorlevel 1 (
  echo.
  echo Unable to start Mingle. Check the error above and Python 3.10+ installation.
  pause
)
