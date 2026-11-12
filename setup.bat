@echo off
rem Smart Irrigation - one-time setup (double-click). Installs Python / Node.js if they are missing.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deployment\scripts\setup.ps1" %*
echo.
pause
