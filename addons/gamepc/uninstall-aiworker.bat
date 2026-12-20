@echo off
rem ModLab AI worker: remove it from this PC again (asks for administrator rights).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-aiworker.ps1"
