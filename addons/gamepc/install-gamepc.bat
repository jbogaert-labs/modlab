@echo off
rem ModLab game PC control: set up OpenSSH on this PC (once). Double-click; Windows asks for administrator rights.
rem The Windows user comes from settings.json (chosen in ModLab); left empty there, it is the user who runs this.
if exist "%~dp0install-gamepc.ps1" goto run
echo Unzip the whole ModLab folder first, then double-click install-gamepc.bat in that folder.
echo Pak eerst de hele ModLab-map uit en dubbelklik dan install-gamepc.bat in die map.
pause
exit /b 1
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-gamepc.ps1"
