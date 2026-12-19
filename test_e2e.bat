@echo off
cd /d "%~dp0"
echo ===== End-to-End tests =====
set HEADED=1
set SLOW_MO=500
".venv\Scripts\python.exe" -m pytest tests/test_e2e.py -v -s
echo.
pause