@echo off
cd /d "%~dp0"
setlocal
set "DASH_MODE="
if "%~1"=="" (
    set "DASH_MODE=--no-browser"
    start "" /B "%ComSpec%" /D /C open_dashboards.cmd 8002
)
set "PY_CMD=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_CMD=%~dp0.venv\Scripts\python.exe"
"%PY_CMD%" "%~dp0run_subscriber.py" %DASH_MODE% %*
if "%~1"=="" pause
