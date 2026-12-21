@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-AnycubicPlugin.ps1" -Uninstall %*
echo.
pause
