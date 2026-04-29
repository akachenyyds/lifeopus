@echo off
setlocal

set "ACTION=%~1"
if "%ACTION%"=="" set "ACTION=status"

powershell -ExecutionPolicy Bypass -File "%~dp0scripts\backend.ps1" -Action "%ACTION%"
exit /b %ERRORLEVEL%
