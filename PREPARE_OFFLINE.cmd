@echo off
setlocal
cd /d "%~dp0"
if not exist wheelhouse mkdir wheelhouse
py -3 -m pip download --only-binary=:all: --dest wheelhouse -r requirements.txt || exit /b 1
echo Copy this folder and wheelhouse to the matching offline Windows machine.
