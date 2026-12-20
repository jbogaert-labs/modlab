# ModLab AI worker: undo install-aiworker.ps1. Started by uninstall-aiworker.bat (asks for administrator rights).
# Removes the scheduled task 'ModLab AI worker', stops the worker, removes the firewall rule 'ModLab AI worker' and
# C:\ProgramData\ModLab\aiworker (private Python, packages, model, logs). Game PC control (SSH) stays as it is.
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param([switch]$NoPause)
$ErrorActionPreference = 'Stop'
$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$($MyInvocation.MyCommand.Path)`"")
    Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -ArgumentList $a
    exit 0
}
$Root = Join-Path $env:ProgramData 'ModLab\aiworker'
if (Get-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName 'ModLab AI worker' -Confirm:$false
    Write-Host "task 'ModLab AI worker' removed"
}
$py = Join-Path $Root 'python'
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($py, [StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host "worker stopped ($($_.ProcessId))" }
Start-Sleep -Seconds 2
& netsh.exe advfirewall firewall delete rule name='ModLab AI worker' 2>&1 | Out-Null
Write-Host "firewall rule 'ModLab AI worker' removed"
if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force; Write-Host "removed: $Root" }
Write-Host ''
Write-Host 'Done. / Klaar.' -ForegroundColor Green
if (-not $NoPause) { Read-Host 'Enter' | Out-Null }
