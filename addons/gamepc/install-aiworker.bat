@echo off
rem ModLab AI worker: let this game PC's NVIDIA GPU work for ModLab while you are not gaming. Double-click; Windows asks for administrator rights.
if exist "%~dp0install-aiworker.ps1" goto run
echo Unzip the whole ModLab folder first, then double-click install-aiworker.bat in that folder.
echo Pak eerst de hele ModLab-map uit en dubbelklik dan install-aiworker.bat in die map.
pause
exit /b 1
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-aiworker.ps1"
