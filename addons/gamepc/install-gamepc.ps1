# ModLab game PC control: set up OpenSSH on the Windows game PC (once). Started by install-gamepc.bat.
#
# What it does (needs administrator rights; asks for them itself):
#   1. OpenSSH server: uses the one that is already there, otherwise installs the latest Win32-OpenSSH MSI from
#      github.com/PowerShell/Win32-OpenSSH (server part only). The MSI must carry a valid Microsoft signature (and
#      the sha256 GitHub lists for it). -Msi <file> uses an MSI you downloaded yourself (no internet needed).
#      No Windows optional features are needed.
#   2. The agent: modlab-gamepc.ps1 + config.json in C:\ProgramData\ModLab\gamepc (only administrators can change it).
#   3. ModLab's key (modlab.pub) for ONE Windows user only, and only usable from ModLab's address to start the agent:
#      from="<address>",restrict,command="...modlab-gamepc.ps1". Administrators: administrators_authorized_keys,
#      other users: <profile>\.ssh\authorized_keys.
#   4. sshd_config: keys only (no passwords), AllowUsers <user>@<address>, no forwarding.
#      Another port than 22 (chosen in ModLab) is set here as well.
#   5. Firewall: one rule 'ModLab SSH' for that port from that address only; the general OpenSSH rule is turned off
#      (uninstall-gamepc turns it on again).
#   6. Starts sshd (automatic start) and prints the host key fingerprint to compare with ModLab.
#
# Settings come from settings.json and modlab.pub next to this script (ModLab fills them in when you download the
# zip). Run it again any time: it replaces its own earlier settings. Remove: uninstall-gamepc.bat.
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param(
    [string]$User = '',
    [string]$AllowFrom = '',
    [string]$Msi = '',
    [string[]]$GameDir = @(),
    [switch]$NoPause
)
$ErrorActionPreference = 'Stop'
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Settings = @{}
try { $Settings = Get-Content -Raw -LiteralPath (Join-Path $Src 'settings.json') | ConvertFrom-Json } catch { }
$Lang = if ($Settings.lang -eq 'nl') { 'nl' } else { 'en' }
function T([string]$nl, [string]$en) { if ($Lang -eq 'nl') { $nl } else { $en } }
function Say([string]$nl, [string]$en, [string]$color = '') {
    if ($color) { Write-Host (T $nl $en) -ForegroundColor $color } else { Write-Host (T $nl $en) }
}
function Stop-Install([string]$nl, [string]$en) {
    Write-Host ''
    Say "Gestopt: $nl" "Stopped: $en" 'Red'
    if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
    exit 1
}
trap {   # without this the elevated window closes before anyone can read the error
    Write-Host ''
    Say "Gestopt door een onverwachte fout: $($_.Exception.Message)" "Stopped by an unexpected error: $($_.Exception.Message)" 'Red'
    if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
    exit 1
}

# ------------------------------------------------------------------ administrator rights
$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $User) { $User = [string]$Settings.user }
if (-not $User) { $User = $env:USERNAME }
if (-not $IsAdmin) {
    Say 'Beheerdersrechten nodig: Windows vraagt nu toestemming.' 'Administrator rights needed: Windows asks for permission now.'
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$($MyInvocation.MyCommand.Path)`"", '-User', "`"$User`"")
    if ($AllowFrom) { $a += @('-AllowFrom', $AllowFrom) }
    if ($Msi) { $a += @('-Msi', "`"$Msi`"") }
    foreach ($g in $GameDir) { $a += @('-GameDir', "`"$g`"") }
    Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -ArgumentList $a
    exit 0
}

# ------------------------------------------------------------------ settings
if (-not $AllowFrom) { $AllowFrom = [string]$Settings.allow_from }
if ($AllowFrom -notmatch '^[0-9A-Fa-f:.]+(/[0-9]{1,3})?$') {
    Stop-Install 'geen geldig adres van de ModLab-server in settings.json (vul het in op de ModLab-pagina en download de zip opnieuw).' `
                 'no valid ModLab server address in settings.json (fill it in on the ModLab page and download the zip again).'
}
$PubFile = Join-Path $Src 'modlab.pub'
$Pub = ''
if (Test-Path -LiteralPath $PubFile) { $Pub = (Get-Content -Raw -LiteralPath $PubFile).Trim() }
if ($Pub -notmatch '^ssh-ed25519 [A-Za-z0-9+/=]{60,} modlab-gamepc$') {
    Stop-Install 'modlab.pub ontbreekt of is geen ModLab-sleutel. Download de zip opnieuw in ModLab.' `
                 'modlab.pub is missing or not a ModLab key. Download the zip again in ModLab.'
}
if ($User -notmatch '^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$') { Stop-Install "ongeldige gebruiker '$User'." "invalid user '$User'." }
$Port = 22
if ($Settings.port) { $Port = [int]$Settings.port }
if ($Port -lt 1 -or $Port -gt 65535) { Stop-Install "ongeldige poort $Port." "invalid port $Port." }

# user: exists? administrator? (well-known SIDs, so it also works on a Dutch or other language Windows)
try {
    $UserSid = (New-Object Security.Principal.NTAccount($env:COMPUTERNAME, $User)).Translate([Security.Principal.SecurityIdentifier])
} catch {
    try { $UserSid = (New-Object Security.Principal.NTAccount($User)).Translate([Security.Principal.SecurityIdentifier]) }
    catch { Stop-Install "Windows-gebruiker '$User' bestaat niet." "Windows user '$User' does not exist." }
}
$AdminGroup = (New-Object Security.Principal.SecurityIdentifier('S-1-5-32-544')).Translate([Security.Principal.NTAccount]).Value.Split('\')[-1]
$UserIsAdmin = $false
try {
    $members = @(([ADSI]"WinNT://./$AdminGroup,group").Invoke('Members') | ForEach-Object {
        $p = ([ADSI]$_).InvokeGet('objectSid'); (New-Object Security.Principal.SecurityIdentifier($p, 0)).Value })
    $UserIsAdmin = $members -contains $UserSid.Value
} catch {
    $UserIsAdmin = [bool](& net.exe localgroup "$AdminGroup" 2>$null | Where-Object { $_.Trim() -ieq $User -or $_.Trim() -like "*\$User" })
}

Write-Host ''
Say 'ModLab game-pc beheer: OpenSSH instellen' 'ModLab game PC control: setting up OpenSSH' 'Cyan'
Write-Host ("  " + (T 'gebruiker:      ' 'user:           ') + $User + $(if ($UserIsAdmin) { T ' (beheerder)' ' (administrator)' } else { '' }))
Write-Host ("  " + (T 'ModLab-server:  ' 'ModLab server:  ') + $AllowFrom)
Write-Host ''
Say 'Hiermee kan ModLab de status van deze pc tonen, processen en een vastgelopen game sluiten, Windows herstarten en logs en crashdumps lezen.' `
    'This lets ModLab show the status of this PC, close processes and a frozen game, restart Windows, and read logs and crash dumps.'
Say 'Dit script verandert het volgende:' 'This script changes the following:'
Say '  - OpenSSH-server (van Microsoft): wordt gedownload en geinstalleerd als hij er nog niet is, en start met Windows mee.' `
    '  - OpenSSH server (by Microsoft): downloaded and installed if it is not there yet, and started with Windows.'
Say '  - SSH laat daarna alleen deze gebruiker toe, alleen vanaf de ModLab-server en alleen met een sleutel. Inloggen met een wachtwoord over SSH gaat uit.' `
    '  - SSH then only lets this user in, only from the ModLab server and only with a key. Password logins over SSH are turned off.'
Say '  - Windows Firewall: een regel voor de ModLab-server; de algemene OpenSSH-regel gaat uit.' `
    '  - Windows Firewall: one rule for the ModLab server; the general OpenSSH rule is turned off.'
Say '  - Een klein script in C:\ProgramData\ModLab\gamepc dat alleen de acties hierboven kent. De gamemap verandert niet.' `
    '  - A small script in C:\ProgramData\ModLab\gamepc that only knows the actions above. The game folder does not change.'
Say 'Weer weghalen: dubbelklik uninstall-gamepc.bat in deze map.' 'To remove it: double-click uninstall-gamepc.bat in this folder.'
Write-Host ''
if (-not $NoPause) {
    $answer = Read-Host (T 'Doorgaan? [J/n]' 'Continue? [Y/n]')
    if ($answer -and $answer -notmatch '^(y|yes|j|ja)$') { Stop-Install 'er is niets veranderd.' 'nothing was changed.' }
    Write-Host ''
}

# ------------------------------------------------------------------ 1. OpenSSH server
function Find-Sshd {
    $svc = Get-CimInstance Win32_Service -Filter "Name='sshd'" -ErrorAction SilentlyContinue
    if ($svc -and $svc.PathName) {
        $p = $svc.PathName.Trim('"')
        if ($p -match '^"?([^"]+?sshd\.exe)') { $p = $Matches[1] }
        if (Test-Path -LiteralPath $p) { return $p }
    }
    foreach ($p in @("$env:ProgramFiles\OpenSSH\sshd.exe", "$env:WINDIR\System32\OpenSSH\sshd.exe")) {
        if (Test-Path -LiteralPath $p) { return $p }
    }
    return $null
}
$OwnSshd = Join-Path $env:ProgramData 'ModLab\gamepc\openssh-installed.txt'
$Sshd = Find-Sshd
if ($Sshd) {
    Say "OpenSSH-server is er al: $Sshd" "OpenSSH server already present: $Sshd" 'Green'
} else {
    if (-not $Msi) {
        Say 'Nieuwste Win32-OpenSSH zoeken op GitHub...' 'Looking up the latest Win32-OpenSSH on GitHub...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $arch = switch ($env:PROCESSOR_ARCHITECTURE) { 'ARM64' { 'ARM64' } 'x86' { 'Win32' } default { 'Win64' } }
        try {
            $rel = Invoke-RestMethod -UseBasicParsing -Headers @{ 'User-Agent' = 'modlab-gamepc' } `
                -Uri 'https://api.github.com/repos/PowerShell/Win32-OpenSSH/releases/latest'
        } catch { Stop-Install "GitHub niet bereikbaar ($($_.Exception.Message)). Download het MSI zelf en gebruik -Msi <bestand>." `
                               "GitHub not reachable ($($_.Exception.Message)). Download the MSI yourself and use -Msi <file>." }
        $asset = @($rel.assets | Where-Object { $_.name -match "^OpenSSH-$arch-v[0-9.]+\.msi$" }) | Select-Object -First 1
        if (-not $asset) { Stop-Install "geen $arch-MSI in release $($rel.tag_name)." "no $arch MSI in release $($rel.tag_name)." }
        $Msi = Join-Path $env:TEMP $asset.name
        Say "Downloaden: $($asset.name) ($($rel.tag_name))" "Downloading: $($asset.name) ($($rel.tag_name))"
        $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $Msi
        $ProgressPreference = $old
        if ($asset.digest -and $asset.digest -match '^sha256:([0-9a-fA-F]{64})$') {
            $want = $Matches[1].ToLowerInvariant()
            $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $Msi).Hash.ToLowerInvariant()
            if ($got -ne $want) { Stop-Install "sha256 van het MSI klopt niet ($got)." "the MSI's sha256 does not match ($got)." }
            Say 'sha256 klopt met GitHub.' 'sha256 matches GitHub.' 'Green'
        }
    }
    if (-not (Test-Path -LiteralPath $Msi)) { Stop-Install "MSI niet gevonden: $Msi" "MSI not found: $Msi" }
    $sig = Get-AuthenticodeSignature -LiteralPath $Msi
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') {
        Stop-Install "het MSI heeft geen geldige Microsoft-handtekening ($($sig.Status))." "the MSI has no valid Microsoft signature ($($sig.Status))."
    }
    Say 'Handtekening: Microsoft, geldig. Installeren (alleen de server)...' 'Signature: Microsoft, valid. Installing (server only)...'
    $p = Start-Process -FilePath "$env:WINDIR\System32\msiexec.exe" -Wait -PassThru `
        -ArgumentList @('/i', "`"$Msi`"", 'ADDLOCAL=Server', '/qn', '/norestart')
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { Stop-Install "msiexec gaf foutcode $($p.ExitCode)." "msiexec returned error $($p.ExitCode)." }
    $Sshd = Find-Sshd
    # uninstall-gamepc.ps1 turns the server off again when it was not there before
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $OwnSshd) | Out-Null
    [IO.File]::WriteAllText($OwnSshd, 'OpenSSH was installed by install-gamepc.ps1', (New-Object Text.ASCIIEncoding))
    if (-not $Sshd) { Stop-Install 'sshd.exe niet gevonden na de installatie.' 'sshd.exe not found after installing.' }
    Say "Geinstalleerd: $Sshd" "Installed: $Sshd" 'Green'
}
$SshDir = Split-Path -Parent $Sshd
$Data = Join-Path $env:ProgramData 'ssh'
$Conf = Join-Path $Data 'sshd_config'
if (-not (Test-Path -LiteralPath $Conf)) {
    # sshd writes its default config and host keys on its first start
    Start-Service sshd -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Stop-Service sshd -ErrorAction SilentlyContinue
}
if (-not (Test-Path -LiteralPath $Conf)) {
    $def = Join-Path $SshDir 'sshd_config_default'
    if (-not (Test-Path -LiteralPath $def)) { Stop-Install 'geen sshd_config gevonden.' 'no sshd_config found.' }
    New-Item -ItemType Directory -Force -Path $Data | Out-Null
    Copy-Item -LiteralPath $def -Destination $Conf
}
if (-not (Get-ChildItem -Path (Join-Path $Data 'ssh_host_*_key') -ErrorAction SilentlyContinue)) {
    & (Join-Path $SshDir 'ssh-keygen.exe') -A 2>&1 | Out-Null
}

# ------------------------------------------------------------------ 2. agent
$Agent = Join-Path $env:ProgramData 'ModLab\gamepc'
New-Item -ItemType Directory -Force -Path $Agent | Out-Null
# Repair installs from older versions whose files ended up unreadable (rights are set again below)
& icacls.exe "$Agent" /reset /T /C /Q | Out-Null
Copy-Item -LiteralPath (Join-Path $Src 'modlab-gamepc.ps1') -Destination $Agent -Force
$cfg = [ordered]@{
    games       = @('forzahorizon6', 'ACValhalla', 'GTA5', 'SanAndreas', 'ViceCity', 'LibertyCity')
    game_dirs   = @($GameDir | Where-Object { $_ })
    log_files   = @('%LOCALAPPDATA%\ForzaHorizon6\report_*\PreCrashReport.xml')
    dump_dirs   = @('%LOCALAPPDATA%\CrashDumps', '%SystemRoot%\Minidump')
    max_dump_mb = 1024
    restart_s   = 15
}
$old = Join-Path $Agent 'config.json'
if (Test-Path -LiteralPath $old) {   # keep what you changed by hand
    try {
        $o = Get-Content -Raw -LiteralPath $old | ConvertFrom-Json
        foreach ($k in @('games', 'log_files', 'dump_dirs', 'max_dump_mb', 'restart_s')) { if ($null -ne $o.$k) { $cfg[$k] = $o.$k } }
        if (-not $GameDir -and $o.game_dirs) { $cfg.game_dirs = $o.game_dirs }
    } catch { }
}
[IO.File]::WriteAllText($old, ($cfg | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding $false))
# SYSTEM and administrators full control, users read and run
& icacls.exe "$Agent" /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
# Children only inherit; (OI)(CI) grants with /T make files unreadable.
& icacls.exe "$Agent\*" /reset /T /C /Q | Out-Null
Say "Agent: $Agent" "Agent: $Agent" 'Green'

# ------------------------------------------------------------------ 3. key for this user only
$Ps = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
$AgentPs1 = Join-Path $Agent 'modlab-gamepc.ps1'
$Line = "from=`"$AllowFrom`",restrict,command=`"$Ps -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $AgentPs1`" $Pub"
function Write-Keys([string]$file, [string[]]$grants) {
    $keep = @()
    if (Test-Path -LiteralPath $file) { $keep = @(Get-Content -LiteralPath $file | Where-Object { $_ -and $_ -notmatch 'modlab-gamepc\s*$' }) }
    $keep += $Line
    [IO.File]::WriteAllText($file, (($keep -join "`n") + "`n"), (New-Object Text.ASCIIEncoding))
    & icacls.exe "$file" /inheritance:r /grant:r @grants /Q | Out-Null
}
# earlier ModLab keys elsewhere (other user, other kind of user) go away first
$AdminKeys = Join-Path $Data 'administrators_authorized_keys'
foreach ($f in @($AdminKeys) + @(Get-ChildItem -Path (Join-Path (Split-Path -Parent $env:PUBLIC) '*\.ssh\authorized_keys') -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })) {
    if ($f -and (Test-Path -LiteralPath $f) -and (Select-String -LiteralPath $f -Pattern 'modlab-gamepc\s*$' -Quiet)) {
        $rest = @(Get-Content -LiteralPath $f | Where-Object { $_ -and $_ -notmatch 'modlab-gamepc\s*$' })
        [IO.File]::WriteAllText($f, $(if ($rest) { ($rest -join "`n") + "`n" } else { '' }), (New-Object Text.ASCIIEncoding))
    }
}
if ($UserIsAdmin) {
    # Win32-OpenSSH reads keys of administrators only from this file (Match Group administrators in sshd_config)
    Write-Keys $AdminKeys @('*S-1-5-18:F', '*S-1-5-32-544:F')
    Say "Sleutel: $AdminKeys" "Key: $AdminKeys" 'Green'
} else {
    $prof = (Get-ItemProperty -LiteralPath "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$($UserSid.Value)" -ErrorAction SilentlyContinue).ProfileImagePath
    if (-not $prof) { Stop-Install "geen profielmap voor '$User': meld je een keer aan als die gebruiker." "no profile folder for '$User': sign in as that user once." }
    $dir = Join-Path $prof '.ssh'
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $f = Join-Path $dir 'authorized_keys'
    Write-Keys $f @("*$($UserSid.Value):F", '*S-1-5-18:F', '*S-1-5-32-544:F')
    Say "Sleutel: $f" "Key: $f" 'Green'
}

# ------------------------------------------------------------------ 4. sshd_config
$Begin = '# >>> ModLab game PC control (install-gamepc.ps1)'
$End = '# <<< ModLab game PC control'
$Allow = "$($User.ToLowerInvariant())@$AllowFrom"
if ($Allow -match '\s') { $Allow = "`"$Allow`"" }   # a space separates two users, unless the name is quoted
$portLine = if ($Port -ne 22) { @("Port $Port") } else { @() }
$block = @($Begin) + $portLine + @(
    'PubkeyAuthentication yes',
    'PasswordAuthentication no',
    'KbdInteractiveAuthentication no',
    "AllowUsers $Allow",
    'AllowTcpForwarding no',
    'AllowAgentForwarding no',
    'PermitTunnel no',
    'GatewayPorts no',
    $End)
$text = [IO.File]::ReadAllText($Conf)
$Backup = "$Conf.modlab-backup"
if (-not (Test-Path -LiteralPath $Backup)) { Copy-Item -LiteralPath $Conf -Destination $Backup }
$text = [regex]::Replace($text, '(?s)' + [regex]::Escape($Begin) + '.*?' + [regex]::Escape($End) + '\r?\n?', '')
# first value wins in sshd_config, so the block goes on top (before any Match block)
$new = ($block -join "`r`n") + "`r`n" + $text
$prev = [IO.File]::ReadAllText($Conf)
[IO.File]::WriteAllText($Conf, $new, (New-Object Text.ASCIIEncoding))
$ErrorActionPreference = 'Continue'   # PowerShell 5.1 turns stderr of a program into an exception with 'Stop'
$check = & $Sshd -t 2>&1
$ErrorActionPreference = 'Stop'
if ($LASTEXITCODE -ne 0) {
    [IO.File]::WriteAllText($Conf, $prev, (New-Object Text.ASCIIEncoding))
    Stop-Install "sshd_config is niet geldig, oude teruggezet: $check" "sshd_config is not valid, old one restored: $check"
}
Say 'sshd_config: alleen sleutels, alleen deze gebruiker vanaf de ModLab-server.' 'sshd_config: keys only, only this user from the ModLab server.' 'Green'

# ------------------------------------------------------------------ 5. firewall
& netsh.exe advfirewall firewall delete rule name='ModLab SSH' 2>&1 | Out-Null
$turnedOff = @()
$offIds = @()
$OffFile = Join-Path $Agent 'firewall-off.txt'
try {
    $rules = @(Get-NetFirewallRule -Direction Inbound -Enabled True -ErrorAction Stop | Where-Object {
        $_.Name -like 'OpenSSH*' -or $_.Name -like 'sshd*' -or $_.DisplayName -like '*OpenSSH*' })
    foreach ($r in $rules) { Disable-NetFirewallRule -Name $r.Name; $turnedOff += $r.DisplayName; $offIds += "id:$($r.Name)" }
} catch {
    foreach ($n in @('OpenSSH SSH Server (sshd)', 'OpenSSH SSH Server Preview (sshd)', 'OpenSSH-Server-In-TCP')) {
        & netsh.exe advfirewall firewall set rule name="$n" new enable=no 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { $turnedOff += $n; $offIds += "name:$n" }
    }
}
if ($offIds) {   # uninstall-gamepc.ps1 turns these on again; keep what an earlier run turned off
    $earlier = @(if (Test-Path -LiteralPath $OffFile) { Get-Content -LiteralPath $OffFile })
    [IO.File]::WriteAllLines($OffFile, [string[]]@(@($earlier) + $offIds | Where-Object { $_ } | Select-Object -Unique), (New-Object Text.UTF8Encoding $false))
}
& netsh.exe advfirewall firewall add rule name='ModLab SSH' dir=in action=allow protocol=TCP localport=$Port `
    remoteip=$AllowFrom program="$Sshd" profile=any enable=yes | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Install 'firewallregel maken mislukt.' 'could not create the firewall rule.' }
Say "Firewall: poort $Port alleen vanaf $AllowFrom." "Firewall: port $Port only from $AllowFrom." 'Green'
if ($turnedOff) { Say "  uitgezet: $($turnedOff -join ', ')" "  turned off: $($turnedOff -join ', ')" }
$fwOff = @(& netsh.exe advfirewall show allprofiles state 2>$null | Where-Object { $_ -match '\b(OFF|UIT)\b' })
if ($fwOff) {
    Say 'Let op: Windows Firewall staat (deels) uit. Dan beperken alleen sshd (AllowUsers) en de sleutel (from=) wie mag verbinden.' `
        'Note: Windows Firewall is (partly) off. Then only sshd (AllowUsers) and the key (from=) limit who can connect.' 'Yellow'
}

# ------------------------------------------------------------------ 6. start
& sc.exe config sshd start= auto | Out-Null
Restart-Service sshd -Force -ErrorAction SilentlyContinue
if ((Get-Service sshd).Status -ne 'Running') { Start-Service sshd }
if ((Get-Service sshd).Status -ne 'Running') { Stop-Install 'sshd start niet.' 'sshd does not start.' }

Write-Host ''
Say 'Klaar. Vergelijk in ModLab (Game-pc beheer > Verbinding testen) deze vingerafdruk:' `
    'Done. In ModLab (Game PC control > Test connection), compare this fingerprint:' 'Cyan'
$hk = Join-Path $Data 'ssh_host_ed25519_key.pub'
if (Test-Path -LiteralPath $hk) { Write-Host ('  ' + (& (Join-Path $SshDir 'ssh-keygen.exe') -l -E sha256 -f $hk)) -ForegroundColor White }
Write-Host ''
if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
