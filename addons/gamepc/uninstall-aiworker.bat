@echo off
rem ModLab AI worker: remove it from this PC again (asks for administrator rights).
if exist "%~dp0uninstall-aiworker.ps1" goto run
echo Unzip the whole ModLab folder first, then double-click uninstall-aiworker.bat in that folder.
echo Pak eerst de hele ModLab-map uit en dubbelklik dan uninstall-aiworker.bat in die map.
pause
exit /b 1
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-aiworker.ps1"
