@echo off
title SkyPlus Web App Server
echo Launching SkyPlus at http://skyplus.com:8000 ...
start "" http://skyplus.com:8000
"C:\Users\Vedashree\AppData\Local\Programs\Python\Python314\python.exe" "%~dp0pwa_app.py"
pause
