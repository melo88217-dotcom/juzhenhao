@echo off
setlocal
cd /d "%~dp0"
npm run dev:safe
if errorlevel 1 (
  echo.
  echo Project failed to start.
  pause
)
