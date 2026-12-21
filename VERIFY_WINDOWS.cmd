@echo off
setlocal
cd /d "%~dp0"
if not exist app.py (
 echo Missing app.py. Check git status and the feature branch. No files were changed.
 exit /b 1
)
if not exist .venv\Scripts\python.exe (
 echo Install AutoTest into .venv first. See API_SCOUT.md.
 exit /b 1
)
if exist vendor\browsers set "PLAYWRIGHT_BROWSERS_PATH=%CD%\vendor\browsers"
set "AUTOTEST_OFFLINE=1"
set "AUTOTEST_HOSTS="
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
.venv\Scripts\python.exe -c "from app import app; import pytest; print('Application import passed')" || exit /b 1
where newman >nul 2>&1 || (
 echo Newman is required on PATH. Stage it before entering the offline environment.
 exit /b 1
)
.venv\Scripts\python.exe verify_release.py
exit /b %errorlevel%
