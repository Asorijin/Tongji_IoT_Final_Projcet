@echo off
cd /d "%~dp0"
set "PY_CMD=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_CMD=%~dp0.venv\Scripts\python.exe"
"%PY_CMD%" "%~dp0run_subscriber.py" %*
if "%~1"=="" pause
