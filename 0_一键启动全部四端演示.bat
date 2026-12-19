@echo off
cd /d "%~dp0"
setlocal
set "DASH_MODE="
if "%~1"=="" set "DASH_MODE=--no-browser"
set "PY_CMD=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_CMD=%~dp0.venv\Scripts\python.exe"
echo ====================================================================
echo   IoT MQTT Weather System - Starting All 4 Nodes...
echo   Python: %PY_CMD%
echo ====================================================================
echo [1/4] Starting MQTT Broker (Port 8000 / MQTT 1883)...
start "1-MQTT_Broker" /D "%~dp0" "%PY_CMD%" "%~dp0run_broker.py" %DASH_MODE% %*
ping -n 3 127.0.0.1 >nul
echo [2/4] Starting MQTT Publisher (Port 8001)...
start "2-MQTT_Publisher" /D "%~dp0" "%PY_CMD%" "%~dp0run_publisher.py" %DASH_MODE% %*
ping -n 2 127.0.0.1 >nul
echo [3/4] Starting MQTT Subscriber (Port 8002)...
start "3-MQTT_Subscriber" /D "%~dp0" "%PY_CMD%" "%~dp0run_subscriber.py" %DASH_MODE% %*
ping -n 2 127.0.0.1 >nul
echo [4/4] Starting MQTT DataAnalysis (Port 8003)...
start "4-MQTT_DataAnalysis" /D "%~dp0" "%PY_CMD%" "%~dp0run_analysis.py" %DASH_MODE% %*
echo.
echo ====================================================================
echo   All 4 services started! Web Dashboards:
echo   1. Broker Control Panel : http://127.0.0.1:8000
echo   2. Publisher GUI        : http://127.0.0.1:8001
echo   3. Subscriber GUI       : http://127.0.0.1:8002
echo   4. Data Analysis GUI    : http://127.0.0.1:8003
echo ====================================================================
if "%~1"=="" call open_dashboards.cmd
