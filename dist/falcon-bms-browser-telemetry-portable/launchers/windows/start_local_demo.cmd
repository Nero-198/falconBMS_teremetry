@echo off
powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0start_local_demo.ps1" -OpenBrowser %*

