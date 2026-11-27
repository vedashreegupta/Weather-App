@echo off
title SkyPulse Custom Domain Setup (skypulse.com)
echo ========================================================
echo   Setting up http://skypulse.com on this PC (No localhost/port)
echo ========================================================
echo.

:: Check for Administrative privileges
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [!] Please right-click this file and select 'Run as Administrator'!
    echo     This is required to map skypulse.com to your local PC.
    echo.
    pause
    exit /b 1
)

:: Add skypulse.com to Windows hosts file if not already present
findstr /i "skypulse.com" "%WINDIR%\System32\drivers\etc\hosts" >nul
if %errorLevel% neq 0 (
    echo 127.0.0.1 skypulse.com >> "%WINDIR%\System32\drivers\etc\hosts"
    echo [+] Added '127.0.0.1 skypulse.com' to Windows hosts file.
) else (
    echo [i] 'skypulse.com' is already mapped in your hosts file.
)

echo.
echo Launching SkyPulse on port 80 (Standard Web Port - No :8000 needed)...
start "" http://skypulse.com
"C:\Users\Vedashree\AppData\Local\Programs\Python\Python314\python.exe" "%~dp0pwa_app.py" --port 80
pause
