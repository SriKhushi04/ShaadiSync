@echo off
cd /d "%~dp0"
call npm.cmd --prefix frontend run build
if errorlevel 1 goto failed
node api\src\server.js --preview
if not errorlevel 1 exit /b 0
:failed
pause
