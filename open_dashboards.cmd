@echo off
setlocal
rem Called with no argument for all consoles or one fixed web port for single-node launch.
set "IOT_WEB_PORTS=8000 8001 8002 8003"
for %%P in (8000 8001 8002 8003) do if "%~1"=="%%P" set "IOT_WEB_PORTS=%%P"
set "URLS="
for %%P in (%IOT_WEB_PORTS%) do call :append %%P
echo Waiting for local dashboards: %URLS%
powershell.exe -NoProfile -NonInteractive -Command "$deadline=(Get-Date).AddSeconds(60); $pending=@($env:IOT_WEB_PORTS.Split(' ')); do { $next=@(); foreach($p in $pending){ $c=New-Object System.Net.Sockets.TcpClient; try { if(-not $c.ConnectAsync('127.0.0.1',[int]$p).Wait(300) -or -not $c.Connected){$next+=$p} } catch { $next+=$p } finally { $c.Dispose() } }; $pending=$next; if(!$pending.Count){exit 0}; Start-Sleep -Milliseconds 350 } while((Get-Date) -lt $deadline); Write-Host ('Still waiting for ports: '+($pending -join ', ')); exit 1"
if errorlevel 1 echo One or more dashboards may require a refresh.
rem Keep the demo separate from elevated or locked personal browser sessions.
set "BROWSER_EXE="
for %%B in ("%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" "%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe") do if not defined BROWSER_EXE if exist "%%~B" set "BROWSER_EXE=%%~B"
if defined BROWSER_EXE for %%B in ("%BROWSER_EXE%") do (
    start "" "%BROWSER_EXE%" --user-data-dir="%LOCALAPPDATA%\TongjiIoTDemo\%%~nxB" --no-first-run --no-default-browser-check --new-window %URLS%
    if not errorlevel 1 exit /b 0
)
for %%P in (%IOT_WEB_PORTS%) do start "" "http://127.0.0.1:%%P/"
exit /b 0

:append
set "URLS=%URLS% http://127.0.0.1:%1/"
exit /b 0
