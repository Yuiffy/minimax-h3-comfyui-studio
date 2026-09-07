@echo off
setlocal

powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0watch_h3_service.ps1"
exit /b %ERRORLEVEL%
