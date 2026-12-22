# ModLab game PC control: undo install-gamepc.ps1. Started by uninstall-gamepc.bat (asks for administrator rights).
#   - removes ModLab's key from administrators_authorized_keys and from every user's authorized_keys;
#   - removes the ModLab block from sshd_config, the 'ModLab SSH' firewall rule and C:\ProgramData\ModLab\gamepc;
#   - turns the general OpenSSH firewall rules on again that the installer turned off;
#   - OpenSSH itself stays installed (remove it under Settings > Apps, or msiexec /x with the same MSI) and is
#     stopped and set to manual start when -StopSshd is given.
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param([switch]$StopSshd, [switch]$NoPause)
$ErrorActionPreference = 'Stop'
$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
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
        Write-Host "key removed: $f"
    }
}
$Conf = Join-Path $Data 'sshd_config'
if (Test-Path -LiteralPath $Conf) {
    $t = [IO.File]::ReadAllText($Conf)
    $n = [regex]::Replace($t, '(?s)# >>> ModLab game PC control.*?# <<< ModLab game PC control\r?\n?', '')
    if ($n -ne $t) { [IO.File]::WriteAllText($Conf, $n, (New-Object Text.ASCIIEncoding)); Write-Host "sshd_config: ModLab block removed" }
}
& netsh.exe advfirewall firewall delete rule name='ModLab SSH' 2>&1 | Out-Null
Write-Host "firewall rule 'ModLab SSH' removed"
$Agent = Join-Path $env:ProgramData 'ModLab\gamepc'
# the general OpenSSH rules that install-gamepc.ps1 turned off
$OffFile = Join-Path $Agent 'firewall-off.txt'
if (Test-Path -LiteralPath $OffFile) {
    foreach ($id in @(Get-Content -LiteralPath $OffFile -Encoding UTF8 | Where-Object { $_ })) {
        $kind, $n = $id -split ':', 2
        try {
            if ($kind -eq 'id') { Enable-NetFirewallRule -Name $n -ErrorAction Stop }
            else { & netsh.exe advfirewall firewall set rule name="$n" new enable=yes | Out-Null }
            Write-Host "firewall rule turned on again: $n"
        } catch { Write-Host "firewall rule not found (any more): $n" }
    }
}
if (Test-Path -LiteralPath $Agent) { Remove-Item -LiteralPath $Agent -Recurse -Force; Write-Host "removed: $Agent" }
if (Get-Service sshd -ErrorAction SilentlyContinue) {
    if ($StopSshd) { Stop-Service sshd -Force; & sc.exe config sshd start= demand | Out-Null; Write-Host 'sshd stopped' }
    else { Restart-Service sshd -Force -ErrorAction SilentlyContinue }
}
Write-Host ''
Write-Host 'Done. / Klaar.' -ForegroundColor Green
if (-not $NoPause) { Read-Host 'Enter' | Out-Null }
