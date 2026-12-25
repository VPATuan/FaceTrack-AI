@echo off
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\docker_local.ps1" -Action Start
if errorlevel 1 (
    pause
    exit /b 1
)
