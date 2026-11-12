@echo off
rem Smart Irrigation - publish this project to your GitHub account (double-click).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deployment\scripts\push-to-github.ps1" %*
echo.
pause
