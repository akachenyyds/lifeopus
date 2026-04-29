@echo off
setlocal

:menu
cls
echo ======================================
echo         LifeOps Backend Control
echo ======================================
echo.
echo   1. Start backend
echo   2. Stop backend
echo   3. Restart backend
echo   4. Show status
echo   5. Exit
echo.
set /p "CHOICE=Choose an option (1-5): "

if "%CHOICE%"=="1" (
    call "%~dp0start_backend.cmd"
    pause
    goto menu
)

if "%CHOICE%"=="2" (
    call "%~dp0stop_backend.cmd"
    pause
    goto menu
)

if "%CHOICE%"=="3" (
    call "%~dp0restart_backend.cmd"
    pause
    goto menu
)

if "%CHOICE%"=="4" (
    call "%~dp0status_backend.cmd"
    pause
    goto menu
)

if "%CHOICE%"=="5" (
    exit /b 0
)

echo Invalid choice.
pause
goto menu
