@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Installeren.ps1" %*
if errorlevel 1 pause
