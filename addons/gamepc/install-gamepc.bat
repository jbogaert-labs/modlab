@echo off
rem ModLab game PC control: set up OpenSSH on this PC (once). Double-click; Windows asks for administrator rights.
rem The Windows user comes from settings.json (chosen in ModLab); left empty there, it is the user who runs this.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-gamepc.ps1"
