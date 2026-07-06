@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-component.ps1" -Component backend
if errorlevel 1 (
  echo.
  echo Backend API failed to start.
  pause
)
