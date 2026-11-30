@echo off
title SkyPlus Custom Domain Setup (skyplus.com)
echo ========================================================
echo   Setting up http://skyplus.com on this PC (No localhost/port)
echo ========================================================
echo.

:: Check for Administrative privileges
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [!] Please right-click this file and select 'Run as Administrator'!
    echo     This is required to map skyplus.com to your local PC.
    echo.
    pause
    exit /b 1
)

:: Add skyplus.com to Windows hosts file if not already present
findstr /i "skyplus.com" "%WINDIR%\System32\drivers\etc\hosts" >nul
if %errorLevel% neq 0 (
    echo 127.0.0.1 skyplus.com >> "%WINDIR%\System32\drivers\etc\hosts"
    echo [+] Added '127.0.0.1 skyplus.com' to Windows hosts file.
) else (
    echo [i] 'skyplus.com' is already mapped in your hosts file.
)

echo.
echo Launching SkyPlus on port 80 (Standard Web Port - No :8000 needed)...
start "" http://skyplus.com
"C:\Users\Vedashree\AppData\Local\Programs\Python\Python314\python.exe" "%~dp0pwa_app.py" --port 80
pause
