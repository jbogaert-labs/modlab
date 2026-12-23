@echo off
rem ModLab game PC control: remove ModLab's key, agent, sshd settings and firewall rule. OpenSSH itself stays.
if exist "%~dp0uninstall-gamepc.ps1" goto run
echo Unzip the whole ModLab folder first, then double-click uninstall-gamepc.bat in that folder.
echo Pak eerst de hele ModLab-map uit en dubbelklik dan uninstall-gamepc.bat in die map.
pause
exit /b 1
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-gamepc.ps1"
