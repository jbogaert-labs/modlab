@echo off
rem ModLab-hulpje installeren (eenmalig). Dubbelklikken. Geen beheerdersrechten nodig.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-helper.ps1"
echo.
pause
