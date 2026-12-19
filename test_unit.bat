@echo off
cd /d "%~dp0"
echo ===== Unit tests =====
".venv\Scripts\python.exe" -m pytest --ignore=tests/test_e2e.py -v
echo.
pause