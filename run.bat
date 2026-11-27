@echo off
title SkyPulse Weather CLI
chcp 65001 >nul
echo.
"C:\Users\Vedashree\AppData\Local\Programs\Python\Python314\python.exe" "%~dp0weather.py" %*
if "%~1"=="" pause
