@echo off
rem ModLab game PC control: set up OpenSSH on this PC (once). Double-click; Windows asks for administrator rights.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-gamepc.ps1" -User "%USERNAME%"
