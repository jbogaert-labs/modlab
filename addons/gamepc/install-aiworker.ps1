# ModLab AI worker on the Windows game PC: turn its NVIDIA GPU into ModLab's AI worker (texture upscaling) while you
# are not gaming. Started by install-aiworker.bat. Run it again any time: it updates and keeps your switch settings.
#
# What it does (needs administrator rights; asks for them itself):
#   1. Checks for an NVIDIA GPU (nvidia-smi).
#   2. A private Python in C:\ProgramData\ModLab\aiworker\python: the official python.org build from the NuGet
#      package 'python' (pinned version, sha256 checked, python.exe must carry a valid Python Software Foundation
#      signature). Nothing is added to PATH, no file associations, no other Python on this PC is touched.
#   3. PyTorch with CUDA (from download.pytorch.org) and the worker's packages (pinned versions, from PyPI).
#   4. The worker (app.py, the same one ModLab runs on a Linux AI server) and the Real-ESRGAN x4plus model
#      (from the Real-ESRGAN GitHub release, sha256 checked).
#   5. config.json: port, the access key ModLab put in settings.json, the games; mode.json: the switch (default:
#      only while no game runs). The ModLab agent may change mode.json, nothing else.
#   6. Firewall: one rule 'ModLab AI worker' for the worker port, only from the ModLab server's address.
#   7. A scheduled task 'ModLab AI worker' (at startup, account LOCAL SERVICE; -AsSystem runs it as SYSTEM) that
#      starts and stops the worker following the switch (modlab-aiworker.ps1). The game folder is never touched.
#   8. When the game PC control agent is installed, its script is updated too (new switch actions).
# Remove: uninstall-aiworker.bat.
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param(
    [string]$AllowFrom = '',
    [string]$TorchIndex = 'https://download.pytorch.org/whl/cu128',
    [switch]$AsSystem,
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

# any error that is not caught below: say so and keep the window open (the elevated window would close otherwise)
trap {
    Write-Host ''
    Say "Gestopt door een onverwachte fout: $($_.Exception.Message)" "Stopped by an unexpected error: $($_.Exception.Message)" 'Red'
    if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
    exit 1
}

# pinned downloads
$PyVersion = '3.13.17'
$PyUrl = "https://api.nuget.org/v3-flatcontainer/python/$PyVersion/python.$PyVersion.nupkg"
$PySha = 'dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5'
$ModelUrl = 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth'
$ModelSha = '4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1'
$Packages = @('fastapi==0.168.3', 'uvicorn==0.58.0', 'python-multipart==0.0.37', 'pillow==13.0.0', 'spandrel==0.4.0')

# ------------------------------------------------------------------ administrator rights
$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
    Say 'Beheerdersrechten nodig: Windows vraagt nu toestemming.' 'Administrator rights needed: Windows asks for permission now.'
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$($MyInvocation.MyCommand.Path)`"", '-TorchIndex', $TorchIndex)
    if ($AllowFrom) { $a += @('-AllowFrom', $AllowFrom) }
    if ($AsSystem) { $a += '-AsSystem' }
    Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -Verb RunAs -ArgumentList $a
    exit 0
}

# ------------------------------------------------------------------ settings
if (-not $AllowFrom) { $AllowFrom = [string]$Settings.allow_from }
if ($AllowFrom -notmatch '^[0-9A-Fa-f:.]+(/[0-9]{1,3})?$') {
    Stop-Install 'geen geldig adres van de ModLab-server in settings.json (vul het in op de ModLab-pagina en download de zip opnieuw).' `
                 'no valid ModLab server address in settings.json (fill it in on the ModLab page and download the zip again).'
}
$Token = [string]$Settings.aiworker_token
if ($Token -notmatch '^[A-Za-z0-9_-]{32,128}$') {
    Stop-Install 'geen sleutel voor de AI-worker in settings.json. Download de zip opnieuw in ModLab.' `
                 'no AI worker key in settings.json. Download the zip again in ModLab.'
}
$Port = 7860
if ($Settings.aiworker_port) { $Port = [int]$Settings.aiworker_port }
if ($TorchIndex -notmatch '^https://download\.pytorch\.org/whl/[a-z0-9]+$') { Stop-Install "ongeldige -TorchIndex: $TorchIndex" "invalid -TorchIndex: $TorchIndex" }
foreach ($f in @('modlab-aiworker.ps1', 'aiworker\app.py', 'aiworker\audio_clean.py')) {
    if (-not (Test-Path -LiteralPath (Join-Path $Src $f))) { Stop-Install "$f ontbreekt in deze map." "$f is missing from this folder." }
}
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

Write-Host ''
Say 'ModLab AI-worker op deze game-pc instellen' 'ModLab AI worker: setting up this game PC' 'Cyan'
Write-Host ("  " + (T 'ModLab-server:  ' 'ModLab server:  ') + $AllowFrom)
Write-Host ("  " + (T 'poort:          ' 'port:           ') + $Port)
Write-Host ''
Say 'Hiermee rekent de NVIDIA-GPU van deze pc voor ModLab (texturen opschalen, opnames opschonen) terwijl je niet gamet.' `
    'This lets the NVIDIA GPU of this PC work for ModLab (upscaling textures, cleaning recordings) while you are not gaming.'
Say 'Dit script verandert het volgende:' 'This script changes the following:'
Say '  - Een eigen Python, PyTorch (eenmalig ~3 GB downloaden) en een AI-model in C:\ProgramData\ModLab\aiworker. Een andere Python op deze pc verandert niet.' `
    '  - A private Python, PyTorch (once ~3 GB to download) and an AI model in C:\ProgramData\ModLab\aiworker. Any other Python on this PC does not change.'
Say '  - Windows Firewall: een regel voor deze poort, alleen vanaf de ModLab-server.' `
    '  - Windows Firewall: one rule for this port, only from the ModLab server.'
Say '  - Een geplande taak "ModLab AI worker" die met Windows start en de GPU vrijgeeft zodra je een game start. De gamemap verandert niet.' `
    '  - A scheduled task "ModLab AI worker" that starts with Windows and frees the GPU as soon as you start a game. The game folder does not change.'
Say 'Weer weghalen: dubbelklik uninstall-aiworker.bat in deze map.' 'To remove it: double-click uninstall-aiworker.bat in this folder.'
Write-Host ''
if (-not $NoPause) {
    $answer = Read-Host (T 'Doorgaan? [J/n]' 'Continue? [Y/n]')
    if ($answer -and $answer -notmatch '^(y|yes|j|ja)$') { Stop-Install 'er is niets veranderd.' 'nothing was changed.' }
    Write-Host ''
}

# ------------------------------------------------------------------ 1. GPU
$Smi = Join-Path $env:WINDIR 'System32\nvidia-smi.exe'
if (-not (Test-Path -LiteralPath $Smi)) { $Smi = Join-Path $env:ProgramFiles 'NVIDIA Corporation\NVSMI\nvidia-smi.exe' }
if (-not (Test-Path -LiteralPath $Smi)) { Stop-Install 'geen NVIDIA-stuurprogramma gevonden (nvidia-smi).' 'no NVIDIA driver found (nvidia-smi).' }
$gpu = (& $Smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>$null | Select-Object -First 1)
if (-not $gpu) { Stop-Install 'nvidia-smi ziet geen GPU.' 'nvidia-smi sees no GPU.' }
Say "GPU: $gpu" "GPU: $gpu" 'Green'

# ------------------------------------------------------------------ folders and rights
$Root = Join-Path $env:ProgramData 'ModLab\aiworker'
$PyDir = Join-Path $Root 'python'
$AppDir = Join-Path $Root 'app'
$Models = Join-Path $Root 'models'
$Tmp = Join-Path $Root 'tmp'
$Logs = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $Root, $AppDir, $Models, $Tmp, $Logs | Out-Null
# Repair installs from older versions whose files ended up unreadable (rights are set again below)
& icacls.exe "$Root" /reset /T /C /Q | Out-Null
$task = Get-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction SilentlyContinue
if ($task) {   # update: stop the guard and the worker first
    Stop-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($PyDir, [StringComparison]::OrdinalIgnoreCase) } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
}
function Get-Sha([string]$f) { (Get-FileHash -Algorithm SHA256 -LiteralPath $f).Hash.ToLowerInvariant() }
function Get-File([string]$url, [string]$dst, [string]$sha) {
    $part = "$dst.part"
    $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
    try { Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $part } finally { $ProgressPreference = $old }
    $got = Get-Sha $part
    if ($got -ne $sha) { Remove-Item -LiteralPath $part -Force; Stop-Install "sha256 klopt niet voor $url ($got)." "sha256 does not match for $url ($got)." }
    Move-Item -LiteralPath $part -Destination $dst -Force
}

# ------------------------------------------------------------------ 2. Python
$Py = Join-Path $PyDir 'python.exe'
$have = ''
if (Test-Path -LiteralPath $Py) { try { $have = (& $Py -c "import platform;print(platform.python_version())" 2>$null) } catch { } }
if ($have -ne $PyVersion) {
    Say "Python $PyVersion downloaden (NuGet-pakket van python.org)..." "Downloading Python $PyVersion (python.org's NuGet package)..."
    $pkg = Join-Path $Tmp "python.$PyVersion.zip"
    Get-File $PyUrl $pkg $PySha
    $ex = Join-Path $Tmp 'python-extract'
    if (Test-Path -LiteralPath $ex) { Remove-Item -LiteralPath $ex -Recurse -Force }
    Expand-Archive -LiteralPath $pkg -DestinationPath $ex -Force
    if (Test-Path -LiteralPath $PyDir) { Remove-Item -LiteralPath $PyDir -Recurse -Force }
    Move-Item -LiteralPath (Join-Path $ex 'tools') -Destination $PyDir
    Remove-Item -LiteralPath $ex -Recurse -Force
    Remove-Item -LiteralPath $pkg -Force
}
$sig = Get-AuthenticodeSignature -LiteralPath $Py
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
    Stop-Install "python.exe heeft geen geldige handtekening van de Python Software Foundation ($($sig.Status))." `
                 "python.exe has no valid Python Software Foundation signature ($($sig.Status))."
}
Say "Python $PyVersion in $PyDir (handtekening geldig)." "Python $PyVersion in $PyDir (signature valid)." 'Green'

# ------------------------------------------------------------------ 3. packages
$env:PYTHONNOUSERSITE = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
function Invoke-Py([string[]]$a, [string]$what) {
    & $Py @a
    if ($LASTEXITCODE -ne 0) { Stop-Install "$what mislukt (exit $LASTEXITCODE)." "$what failed (exit $LASTEXITCODE)." }
}
& $Py -m pip --version 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Invoke-Py @('-m', 'ensurepip', '--default-pip') 'pip' }
Say 'PyTorch met CUDA installeren (eenmalig ~3 GB, duurt enkele minuten)...' 'Installing PyTorch with CUDA (once ~3 GB, takes a few minutes)...'
Invoke-Py @('-m', 'pip', 'install', '--no-warn-script-location', '--index-url', $TorchIndex, 'torch', 'torchvision') 'PyTorch'
$pin = Join-Path $Tmp 'torch-pin.txt'
& $Py -m pip freeze | Where-Object { $_ -match '^(torch|torchvision)==' } | Set-Content -LiteralPath $pin -Encoding ASCII
Say 'Pakketten van de worker installeren...' 'Installing the worker packages...'
Invoke-Py (@('-m', 'pip', 'install', '--no-warn-script-location', '-c', $pin) + $Packages) 'pip install'
$cuda = (& $Py -c "import torch;print(torch.cuda.is_available())" 2>$null)
if ($cuda -ne 'True') { Stop-Install 'PyTorch ziet de GPU niet (CUDA). Werk het NVIDIA-stuurprogramma bij en probeer opnieuw.' 'PyTorch does not see the GPU (CUDA). Update the NVIDIA driver and try again.' }
Say 'PyTorch ziet de GPU.' 'PyTorch sees the GPU.' 'Green'

# ------------------------------------------------------------------ 4. worker and model
Copy-Item -LiteralPath (Join-Path $Src 'aiworker\app.py') -Destination $AppDir -Force
Copy-Item -LiteralPath (Join-Path $Src 'aiworker\audio_clean.py') -Destination $AppDir -Force
Copy-Item -LiteralPath (Join-Path $Src 'modlab-aiworker.ps1') -Destination $Root -Force
$model = Join-Path $Models 'RealESRGAN_x4plus.pth'
if (-not (Test-Path -LiteralPath $model) -or (Get-Sha $model) -ne $ModelSha) {
    Say 'Model Real-ESRGAN x4plus downloaden (64 MB)...' 'Downloading the Real-ESRGAN x4plus model (64 MB)...'
    Get-File $ModelUrl $model $ModelSha
}
Say 'Worker en model staan klaar.' 'Worker and model are in place.' 'Green'

# ------------------------------------------------------------------ 5. settings
$cfgFile = Join-Path $Root 'config.json'
$cfg = [ordered]@{ port = $Port; token = $Token; idle_minutes = 2; tile = 512
                   games = @('forzahorizon6', 'ACValhalla', 'GTA5', 'SanAndreas', 'ViceCity', 'LibertyCity') }
$agentCfg = Join-Path $env:ProgramData 'ModLab\gamepc\config.json'
try { $ac = Get-Content -Raw -LiteralPath $agentCfg | ConvertFrom-Json; if ($ac.games) { $cfg.games = @($ac.games) } } catch { }
try {
    $o = Get-Content -Raw -LiteralPath $cfgFile | ConvertFrom-Json
    foreach ($k in @('idle_minutes', 'tile', 'games')) { if ($null -ne $o.$k) { $cfg[$k] = $o.$k } }
} catch { }
[IO.File]::WriteAllText($cfgFile, ($cfg | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding $false))
$modeFile = Join-Path $Root 'mode.json'
if (-not (Test-Path -LiteralPath $modeFile)) {
    [IO.File]::WriteAllText($modeFile, '{"mode": "idle", "hours": ""}', (New-Object Text.UTF8Encoding $false))
}

# rights: SYSTEM and administrators full control; the worker account reads and runs, and writes only tmp and logs;
# the ModLab user (agent) may change mode.json only
if ($AsSystem) {
    Write-Warning 'The AI worker will run as SYSTEM: its image, audio and model parsers then have full control of this PC. Use this only temporarily; the default (LOCAL SERVICE) is safer.'
}
$Acct = if ($AsSystem) { '*S-1-5-18' } else { '*S-1-5-19' }
& icacls.exe "$Root" /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "$($Acct):(OI)(CI)RX" '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
# Children only inherit from the root. Never combine (OI)(CI) grants with /T: on files that
# leaves ACEs that do not apply to the file itself, so nobody can read it any more.
& icacls.exe "$Root\*" /reset /T /C /Q | Out-Null
& icacls.exe "$cfgFile" /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' "$($Acct):R" /Q | Out-Null
foreach ($d in @($Tmp, $Logs)) { & icacls.exe "$d" /grant "$($Acct):(OI)(CI)M" /Q | Out-Null }
$AgentUser = [string]$Settings.user
if ($AgentUser) {
    try {
        $sid = (New-Object Security.Principal.NTAccount($AgentUser)).Translate([Security.Principal.SecurityIdentifier]).Value
        & icacls.exe "$modeFile" /grant "*$($sid):M" /Q | Out-Null
    } catch { Say "Let op: gebruiker '$AgentUser' niet gevonden; de schakelaar in ModLab werkt dan alleen als die gebruiker beheerder is." `
                   "Note: user '$AgentUser' not found; the switch in ModLab then only works if that user is an administrator." 'Yellow' }
}
Say "Instellingen: $Root" "Settings: $Root" 'Green'

# ------------------------------------------------------------------ 6. firewall
& netsh.exe advfirewall firewall delete rule name='ModLab AI worker' 2>&1 | Out-Null
& netsh.exe advfirewall firewall add rule name='ModLab AI worker' dir=in action=allow protocol=TCP localport=$Port `
    remoteip=$AllowFrom program="$Py" profile=any enable=yes | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Install 'firewallregel maken mislukt.' 'could not create the firewall rule.' }
Say "Firewall: poort $Port alleen vanaf $AllowFrom." "Firewall: port $Port only from $AllowFrom." 'Green'

# ------------------------------------------------------------------ 7. scheduled task
$Ps = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
$guard = Join-Path $Root 'modlab-aiworker.ps1'
$action = New-ScheduledTaskAction -Execute $Ps -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$guard`"" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = if ($AsSystem) { New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Limited }
             else { New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount -RunLevel Limited }  # LOCAL SERVICE by SID: the name differs per Windows language
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName 'ModLab AI worker' -Action $action -Trigger $trigger -Principal $principal -Settings $set `
    -Description 'ModLab AI worker: starts and stops the AI worker following the switch in ModLab (C:\ProgramData\ModLab\aiworker).' -Force | Out-Null
Start-ScheduledTask -TaskName 'ModLab AI worker'
Say 'Taak "ModLab AI worker" staat klaar en draait.' 'Task "ModLab AI worker" is set up and running.' 'Green'

# ------------------------------------------------------------------ 8. agent update
$agentDir = Join-Path $env:ProgramData 'ModLab\gamepc'
if ((Test-Path -LiteralPath $agentDir) -and (Test-Path -LiteralPath (Join-Path $Src 'modlab-gamepc.ps1'))) {
    Copy-Item -LiteralPath (Join-Path $Src 'modlab-gamepc.ps1') -Destination $agentDir -Force
    Say 'Game-pc agent bijgewerkt (schakelaar vanuit ModLab).' 'Game PC agent updated (switch from ModLab).' 'Green'
} else {
    Say 'Game-pc beheer is hier niet geinstalleerd: de schakelaar in ModLab werkt pas na install-gamepc.bat.' `
        'Game PC control is not installed here: the switch in ModLab works only after install-gamepc.bat.' 'Yellow'
}

# ------------------------------------------------------------------ check
Write-Host ''
$state = $null
for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Seconds 5
    try { $state = Get-Content -Raw -LiteralPath (Join-Path $Tmp 'state.json') | ConvertFrom-Json } catch { }
    if ($state -and -not $state.want) { break }
    if ($state -and $state.running) {
        try {
            $h = Invoke-RestMethod -UseBasicParsing -TimeoutSec 4 -Uri "http://127.0.0.1:$Port/health"
            if ($h.ok) { Say "Worker antwoordt: $($h.device), $($h.gpu)." "Worker answers: $($h.device), $($h.gpu)." 'Green'; break }
        } catch { }
    }
}
if ($state -and -not $state.want) {
    Say "Worker staat nu niet aan (reden: $($state.reason)); de taak start hem zodra het mag." `
        "The worker is not on now (reason: $($state.reason)); the task starts it as soon as it may." 'Yellow'
} elseif (-not $state -or -not $state.running) {
    Say "De worker start niet: zie $Logs\worker.err.log" "The worker does not start: see $Logs\worker.err.log" 'Yellow'
}
Write-Host ''
Say 'Klaar. Zet in ModLab (Game-pc beheer > AI-worker) de schakelaar en kies "Gebruik als AI-worker".' `
    'Done. In ModLab (Game PC control > AI worker), set the switch and choose "Use as AI worker".' 'Cyan'
Write-Host ''
if (-not $NoPause) { Read-Host (T 'Druk op Enter om te sluiten' 'Press Enter to close') | Out-Null }
