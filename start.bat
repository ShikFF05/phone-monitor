@echo off
chcp 65001 >nul
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq PhoneMonitor.exe" | find /I "PhoneMonitor.exe" >nul
if %errorlevel%==0 (
  echo Phone Monitor is already running.
  timeout /t 2 >nul
  exit /b
)
start "" "%~dp0PhoneMonitor.exe"
