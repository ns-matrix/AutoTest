@echo off
setlocal
cd /d "%~dp0"
set "AUTOTEST_OFFLINE=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if not exist .offline\Scripts\python.exe py -3 -m venv .offline
if not exist .offline\Scripts\python.exe exit /b 1
.offline\Scripts\python.exe -m pip install --no-index --find-links=wheelhouse -r requirements.txt || exit /b 1
.offline\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 3030
