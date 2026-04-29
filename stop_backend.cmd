@echo off
setlocal

powershell -ExecutionPolicy Bypass -File "%~dp0scripts\stop_backend.ps1"
exit /b %ERRORLEVEL%
