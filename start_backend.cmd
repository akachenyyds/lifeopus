@echo off
setlocal

powershell -ExecutionPolicy Bypass -File "%~dp0scripts\start_backend.ps1"
exit /b %ERRORLEVEL%
