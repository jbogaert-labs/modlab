@echo off
rem ModLab AI worker: let this game PC's NVIDIA GPU work for ModLab while you are not gaming. Double-click; Windows asks for administrator rights.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-aiworker.ps1"
