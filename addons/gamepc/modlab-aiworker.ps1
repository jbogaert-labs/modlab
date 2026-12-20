# ModLab AI worker guard for the Windows game PC (installed by install-aiworker.ps1).
#
# Runs as a scheduled task at startup (account: LOCAL SERVICE unless installed with -AsSystem) and decides every
# 10 seconds whether the AI worker (upscaler/app.py under uvicorn, the same worker ModLab uses on a Linux AI server)
# may run:
#   mode off     never
#   mode idle    only while no game runs, and only after the last game closed at least idle_minutes ago (default)
#   mode always  always, also while gaming
#   hours        optional window such as 22-08 (from 22:00 to 08:00); empty = all day. Applies to idle and always.
# When the worker may not run it is stopped at once, so the game gets the GPU and its memory back.
#
# Files in C:\ProgramData\ModLab\aiworker
#   config.json   port, token, games, idle_minutes (written by the installer; administrators only)
#   mode.json     mode and hours (written by the ModLab agent when you flip the switch in ModLab)
#   tmp\state.json  what the guard sees and does (read by the agent for the ModLab page)
#   logs\worker.log the worker's own output
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param([switch]$Once)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = Join-Path $Root 'python\python.exe'
$App = Join-Path $Root 'app'
$Tmp = Join-Path $Root 'tmp'
$Logs = Join-Path $Root 'logs'
$StateFile = Join-Path $Tmp 'state.json'
$LogFile = Join-Path $Logs 'worker.log'
$ErrFile = Join-Path $Logs 'worker.err.log'
$PollS = 10
$Account = try { [Security.Principal.WindowsIdentity]::GetCurrent().Name } catch { [Environment]::UserName }
$MaxCrashes = 5          # in CrashWindowS: then wait until the settings change
$CrashWindowS = 600

function Read-JsonFile([string]$path) {
    try { if (Test-Path -LiteralPath $path) { return (Get-Content -Raw -LiteralPath $path | ConvertFrom-Json) } } catch { }
    return $null
}
function Write-State($o) {
    try {
        $tmpf = "$StateFile.part"
        [IO.File]::WriteAllText($tmpf, ($o | ConvertTo-Json -Depth 4 -Compress), (New-Object Text.UTF8Encoding $false))
        Move-Item -LiteralPath $tmpf -Destination $StateFile -Force
    } catch { }
}
function Get-Now { [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }

function Test-Hours([string]$hours) {
    if (-not $hours -or $hours -eq 'all') { return $true }
    if ($hours -notmatch '^([01][0-9]|2[0-3])-([01][0-9]|2[0-3])$') { return $true }
    $from = [int]$Matches[1]; $to = [int]$Matches[2]; $h = (Get-Date).Hour
    if ($from -eq $to) { return $true }
    if ($from -lt $to) { return ($h -ge $from -and $h -lt $to) }
    return ($h -ge $from -or $h -lt $to)
}

function Get-Settings {
    $c = Read-JsonFile (Join-Path $Root 'config.json')
    $m = Read-JsonFile (Join-Path $Root 'mode.json')
    $s = @{ port = 7860; token = ''; games = @('forzahorizon6', 'ACValhalla', 'GTA5', 'SanAndreas', 'ViceCity', 'LibertyCity')
            idle_minutes = 2; mode = 'idle'; hours = ''; tile = 512 }
    if ($c) {
        if ($c.port) { $s.port = [int]$c.port }
        if ($c.token) { $s.token = [string]$c.token }
        if ($c.games) { $s.games = @($c.games | ForEach-Object { [string]$_ }) }
        if ($null -ne $c.idle_minutes) { $s.idle_minutes = [int]$c.idle_minutes }
        if ($c.tile) { $s.tile = [int]$c.tile }
        if ($c.mode) { $s.mode = [string]$c.mode }
        if ($null -ne $c.hours) { $s.hours = [string]$c.hours }
    }
    if ($m) {
        if ($m.mode) { $s.mode = [string]$m.mode }
        if ($null -ne $m.hours) { $s.hours = [string]$m.hours }
    }
    if (@('off', 'idle', 'always') -notcontains $s.mode) { $s.mode = 'idle' }
    $s.games = @($s.games | ForEach-Object { $_.ToLowerInvariant() -replace '\.exe$', '' })
    $s
}

function Start-Worker($s) {
    foreach ($f in @($LogFile, $ErrFile)) {
        try { if ((Test-Path -LiteralPath $f) -and (Get-Item -LiteralPath $f).Length -gt 10MB) { Move-Item -LiteralPath $f -Destination "$f.old" -Force } } catch { }
    }
    $env:AI_WORKER_TOKEN = $s.token
    $env:WORKER_PORT = [string]$s.port
    $env:UPSCALE_MODEL_DIR = (Join-Path $Root 'models')
    $env:UPSCALE_TILE = [string]$s.tile
    $env:WORKER_VERSION = 'gamepc'
    $env:TEMP = $Tmp; $env:TMP = $Tmp
    $env:TORCH_HOME = (Join-Path $Tmp 'torch')
    $env:CUDA_CACHE_PATH = (Join-Path $Tmp 'cuda-cache')
    $env:PYTHONUNBUFFERED = '1'
    $env:PYTHONNOUSERSITE = '1'
    $a = @('-m', 'uvicorn', 'app:app', '--host', '0.0.0.0', '--port', [string]$s.port, '--no-access-log')
    $sp = @{ FilePath = $Py; ArgumentList = $a; WorkingDirectory = $App; PassThru = $true
             RedirectStandardOutput = $LogFile; RedirectStandardError = $ErrFile }
    if ($env:OS -eq 'Windows_NT') { $sp.WindowStyle = 'Hidden' }
    Start-Process @sp
}

function Stop-Worker($p) {
    if ($p -and -not $p.HasExited) {
        try { Stop-Process -Id $p.Id -Force } catch { }
        try { [void]$p.WaitForExit(10000) } catch { }
    }
}

New-Item -ItemType Directory -Force -Path $Tmp, $Logs | Out-Null
$proc = $null
$lastGame = 0
$crashes = New-Object System.Collections.ArrayList
$lastKey = ''
$started = $null
$lastError = ''
while ($true) {
    $s = Get-Settings
    $now = Get-Now
    $running = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $s.games -contains $_.ProcessName.ToLowerInvariant() } |
                 ForEach-Object { $_.ProcessName })
    if ($running.Count) { $lastGame = $now }
    $inHours = Test-Hours $s.hours
    $quietS = if ($lastGame) { $now - $lastGame } else { $null }
    $reason = ''
    if ($s.mode -eq 'off') { $want = $false; $reason = 'off' }
    elseif (-not $inHours) { $want = $false; $reason = 'outside-hours' }
    elseif ($s.mode -eq 'always') { $want = $true; $reason = 'always' }
    elseif ($running.Count) { $want = $false; $reason = 'gaming' }
    elseif ($lastGame -and $quietS -lt ($s.idle_minutes * 60)) { $want = $false; $reason = 'cooldown' }
    else { $want = $true; $reason = 'idle' }

    # a change of settings forgives earlier crashes
    $key = "$($s.mode)|$($s.hours)|$($s.port)"
    if ($key -ne $lastKey) { $crashes.Clear(); $lastKey = $key; $lastError = '' }
    while ($crashes.Count -and $crashes[0] -lt $now - $CrashWindowS) { $crashes.RemoveAt(0) }

    if ($proc -and $proc.HasExited) {
        $code = $null
        try { $code = $proc.ExitCode } catch { }
        if ($want) {
            [void]$crashes.Add($now)
            $tail = ''
            try { $tail = ((Get-Content -LiteralPath $ErrFile -Tail 3 -ErrorAction SilentlyContinue) -join ' ').Trim() } catch { }
            $lastError = "worker stopped (exit $code) $tail".Trim()
            if ($lastError.Length -gt 400) { $lastError = $lastError.Substring(0, 400) }
        }
        $proc = $null; $started = $null
    }
    if ($want -and $crashes.Count -ge $MaxCrashes) { $want = $false; $reason = 'crashing' }
    if ($want -and -not $proc) {
        try { $proc = Start-Worker $s; $started = $now } catch { [void]$crashes.Add($now); $lastError = $_.Exception.Message }
    } elseif (-not $want -and $proc) {
        Stop-Worker $proc
        $proc = $null; $started = $null
    }
    Write-State ([ordered]@{ time = $now; mode = $s.mode; hours = $s.hours; idle_minutes = $s.idle_minutes
                             want = $want; reason = $reason; running = [bool]$proc; pid = $(if ($proc) { $proc.Id } else { $null })
                             since = $started; games_running = $running; last_game = $(if ($lastGame) { $lastGame } else { $null })
                             crashes = $crashes.Count; last_error = $lastError; port = $s.port
                             account = $Account })
    if ($Once) { Stop-Worker $proc; break }
    Start-Sleep -Seconds $PollS
}
