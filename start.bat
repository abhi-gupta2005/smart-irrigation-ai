@echo off
rem Smart Irrigation - start the backend and the web application (double-click).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deployment\scripts\start.ps1" %*
if errorlevel 1 pause
