@echo off
echo Stopping all IoT MQTT demo processes and Mosquitto...
taskkill /F /IM mosquitto.exe >nul 2>&1
taskkill /F /IM MQTT_Broker.exe >nul 2>&1
taskkill /F /IM MQTT_Publisher.exe >nul 2>&1
taskkill /F /IM MQTT_Subscriber.exe >nul 2>&1
taskkill /F /IM MQTT_DataAnalysis.exe >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq 1-MQTT_Broker*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq 2-MQTT_Publisher*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq 3-MQTT_Subscriber*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq 4-MQTT_DataAnalysis*" >nul 2>&1
echo All processes stopped.
if "%~1"=="" ping -n 3 127.0.0.1 >nul
