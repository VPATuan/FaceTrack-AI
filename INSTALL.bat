@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\startup.ps1" -Action Install
set "result=%ERRORLEVEL%"
if not "%result%"=="0" pause
exit /b %result%

