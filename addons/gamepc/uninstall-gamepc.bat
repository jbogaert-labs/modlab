@echo off
rem ModLab game PC control: remove ModLab's key, agent, sshd settings and firewall rule. OpenSSH itself stays.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-gamepc.ps1"
