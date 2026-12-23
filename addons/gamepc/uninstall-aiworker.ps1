# ModLab AI worker: undo install-aiworker.ps1. Started by uninstall-aiworker.bat (asks for administrator rights).
# Removes the scheduled task 'ModLab AI worker', stops the worker, removes the firewall rule 'ModLab AI worker' and
# C:\ProgramData\ModLab\aiworker (private Python, packages, model, logs). Game PC control (SSH) stays as it is.
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param([switch]$NoPause)
$ErrorActionPreference = 'Stop'
$Settings = $null
try { $Settings = Get-Content -Raw -LiteralPath (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'settings.json') | ConvertFrom-Json } catch { }
$Lang = if ($Settings -and $Settings.lang -eq 'nl') { 'nl' } else { 'en' }
function T([string]$nl, [string]$en) { if ($Lang -eq 'nl') { $nl } else { $en } }
trap {   # without this the elevated window closes before anyone can read the error
    Write-Host ''
    Write-Host (T "Gestopt door een onverwachte fout: $($_.Exception.Message)" "Stopped by an unexpected error: $($_.Exception.Message)") -ForegroundColor Red
    if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
    exit 1
}
$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
    Write-Host (T 'Beheerdersrechten nodig: Windows vraagt nu toestemming.' 'Administrator rights needed: Windows asks for permission now.')
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$($MyInvocation.MyCommand.Path)`"")
    Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -ArgumentList $a
    exit 0
}
$Root = Join-Path $env:ProgramData 'ModLab\aiworker'
if (Get-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName 'ModLab AI worker' -Confirm:$false
    Write-Host (T "taak 'ModLab AI worker' verwijderd" "task 'ModLab AI worker' removed")
}
$py = Join-Path $Root 'python'
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($py, [StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host (T "worker gestopt ($($_.ProcessId))" "worker stopped ($($_.ProcessId))") }
Start-Sleep -Seconds 2
& netsh.exe advfirewall firewall delete rule name='ModLab AI worker' 2>&1 | Out-Null
Write-Host (T "firewallregel 'ModLab AI worker' verwijderd" "firewall rule 'ModLab AI worker' removed")
if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force; Write-Host (T "verwijderd: $Root" "removed: $Root") }
Write-Host ''
Write-Host (T 'Klaar.' 'Done.') -ForegroundColor Green
if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
