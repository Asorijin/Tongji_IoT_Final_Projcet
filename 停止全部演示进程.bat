@echo off
setlocal
cd /d "%~dp0"
set "STORE=%~dp0storage"
if defined IOT_STORAGE_DIR set "STORE=%IOT_STORAGE_DIR%"
if not exist "%STORE%\" exit /b 0
for %%P in (8001 8002 8003 8000) do echo stop>"%STORE%\stop-%%P"
echo Shutdown requested for this demo. Wait for the four windows to close.
