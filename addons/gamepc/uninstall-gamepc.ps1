# ModLab game PC control: undo install-gamepc.ps1. Started by uninstall-gamepc.bat (asks for administrator rights).
#   - removes ModLab's key from administrators_authorized_keys and from every user's authorized_keys;
#   - removes the ModLab block from sshd_config, the 'ModLab SSH' firewall rule and C:\ProgramData\ModLab\gamepc;
#   - OpenSSH was there before ModLab: turns the general OpenSSH firewall rules on again that the installer turned off;
#   - OpenSSH was installed by install-gamepc.ps1 (or -StopSshd is given): stops it, sets it to manual start and leaves
#     those firewall rules off, so this PC is as closed as it was before;
#   - OpenSSH itself stays installed (remove it under Settings > Apps, or msiexec /x with the same MSI).
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param([switch]$StopSshd, [switch]$NoPause)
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
    if ($StopSshd) { $a += '-StopSshd' }
    Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -ArgumentList $a
    exit 0
}
$Data = Join-Path $env:ProgramData 'ssh'
$files = @(Join-Path $Data 'administrators_authorized_keys') +
         @(Get-ChildItem -Path (Join-Path (Split-Path -Parent $env:PUBLIC) '*\.ssh\authorized_keys') -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
foreach ($f in $files) {
    if ((Test-Path -LiteralPath $f) -and (Select-String -LiteralPath $f -Pattern 'modlab-gamepc\s*$' -Quiet)) {
        $rest = @(Get-Content -LiteralPath $f | Where-Object { $_ -and $_ -notmatch 'modlab-gamepc\s*$' })
        [IO.File]::WriteAllText($f, $(if ($rest) { ($rest -join "`n") + "`n" } else { '' }), (New-Object Text.ASCIIEncoding))
        Write-Host (T "sleutel verwijderd: $f" "key removed: $f")
    }
}
$Conf = Join-Path $Data 'sshd_config'
if (Test-Path -LiteralPath $Conf) {
    $t = [IO.File]::ReadAllText($Conf)
    $n = [regex]::Replace($t, '(?s)# >>> ModLab game PC control.*?# <<< ModLab game PC control\r?\n?', '')
    if ($n -ne $t) { [IO.File]::WriteAllText($Conf, $n, (New-Object Text.ASCIIEncoding)); Write-Host (T 'sshd_config: ModLab-blok verwijderd' 'sshd_config: ModLab block removed') }
}
& netsh.exe advfirewall firewall delete rule name='ModLab SSH' 2>&1 | Out-Null
Write-Host (T "firewallregel 'ModLab SSH' verwijderd" "firewall rule 'ModLab SSH' removed")
$Agent = Join-Path $env:ProgramData 'ModLab\gamepc'
if (Test-Path -LiteralPath (Join-Path $Agent 'openssh-installed.txt')) { $StopSshd = $true }
# the general OpenSSH rules that install-gamepc.ps1 turned off
$OffFile = Join-Path $Agent 'firewall-off.txt'
if (-not $StopSshd -and (Test-Path -LiteralPath $OffFile)) {
    foreach ($id in @(Get-Content -LiteralPath $OffFile -Encoding UTF8 | Where-Object { $_ })) {
        $kind, $n = $id -split ':', 2
        try {
            if ($kind -eq 'id') { Enable-NetFirewallRule -Name $n -ErrorAction Stop }
            else { & netsh.exe advfirewall firewall set rule name="$n" new enable=yes | Out-Null }
            Write-Host (T "firewallregel weer aangezet: $n" "firewall rule turned on again: $n")
        } catch { Write-Host (T "firewallregel niet (meer) gevonden: $n" "firewall rule not found (any more): $n") }
    }
}
if (Test-Path -LiteralPath $Agent) { Remove-Item -LiteralPath $Agent -Recurse -Force; Write-Host (T "verwijderd: $Agent" "removed: $Agent") }
if (Get-Service sshd -ErrorAction SilentlyContinue) {
    if ($StopSshd) { Stop-Service sshd -Force; & sc.exe config sshd start= demand | Out-Null; Write-Host (T 'OpenSSH-server gestopt; hij start niet meer mee met Windows. Helemaal weghalen: Instellingen > Apps > OpenSSH.' 'OpenSSH server stopped; it no longer starts with Windows. To remove it completely: Settings > Apps > OpenSSH.') }
    else { Restart-Service sshd -Force -ErrorAction SilentlyContinue }
}
Write-Host ''
Write-Host (T 'Klaar.' 'Done.') -ForegroundColor Green
if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
