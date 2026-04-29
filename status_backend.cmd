@echo off
setlocal

powershell -ExecutionPolicy Bypass -File "%~dp0scripts\status_backend.ps1"
exit /b %ERRORLEVEL%
