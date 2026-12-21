# ModLab game PC agent (ModLab > Admin > Game PC control).
#
# Runs ONLY as the forced command of ModLab's SSH key: authorized_keys has
#   from="<ModLab>",restrict,command="powershell ... -File C:\ProgramData\ModLab\gamepc\modlab-gamepc.ps1" ssh-ed25519 ...
# so whatever ModLab asks, Windows starts this script and nothing else. ModLab's request arrives in
# SSH_ORIGINAL_COMMAND (or, as a fallback, as the first line on stdin): one action and at most one argument.
# Unknown actions and arguments are refused. The answer is one line of JSON; 'dump' adds base64 lines after it.
#
# Actions
#   ping              agent version, computer and user name
#   status            uptime, memory, disks, which games run
#   processes         biggest processes (memory), games and protected processes marked
#   kill-game         force-close the games in config.json
#   kill <pid>        force-close one process (not a protected system process)
#   restart           restart Windows in 15 seconds; restart-cancel stops that
#   logs | log <id>   list the log sources / the end of one (files from config.json, Windows event logs)
#   dumps | dump <id> list crash dumps / send one of a game (base64)
#   aiworker          state of the AI worker (install-aiworker.ps1): switch, running, why
#   aiworker-mode <off|idle|always>, aiworker-hours <all|HH-HH>
#                     flip the AI worker switch (writes C:\ProgramData\ModLab\aiworker\mode.json, nothing else)
#
# Settings: config.json next to this script (written by install-gamepc.ps1; only administrators can change it).
# This file is pure ASCII on purpose: Windows PowerShell 5.1 reads scripts without BOM as ANSI.
param()
$ErrorActionPreference = 'Stop'
$AgentVersion = 2
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }

function Write-Json($o) {
    [Console]::Out.Write(($o | ConvertTo-Json -Depth 6 -Compress))
    [Console]::Out.Write("`n")
    [Console]::Out.Flush()
}
function Fail([string]$code, [string]$msg) {
    Write-Json @{ ok = $false; error = $code; message = $msg }
    exit 2
}

# ------------------------------------------------------------------ settings
$Cfg = @{
    games       = @('forzahorizon6', 'ACValhalla', 'GTA5', 'SanAndreas', 'ViceCity', 'LibertyCity')
    game_dirs   = @()
    log_files   = @('%LOCALAPPDATA%\ForzaHorizon6\report_*\PreCrashReport.xml')
    dump_dirs   = @('%LOCALAPPDATA%\CrashDumps', '%SystemRoot%\Minidump')
    max_dump_mb = 1024
    restart_s   = 15
}
$Protected = @('system', 'idle', 'registry', 'smss', 'csrss', 'wininit', 'winlogon', 'services', 'lsass', 'lsaiso',
               'svchost', 'dwm', 'fontdrvhost', 'sshd', 'sshd-session', 'conhost', 'memory compression', 'msmpeng',
               'secure system', 'spoolsv', 'explorer', 'sihost', 'ctfmon', 'taskhostw', 'runtimebroker', 'init',
               'systemd', 'powershell', 'pwsh', 'cmd')
$cfgFile = Join-Path $Here 'config.json'
if (Test-Path -LiteralPath $cfgFile) {
    try {
        $c = Get-Content -Raw -LiteralPath $cfgFile | ConvertFrom-Json
        foreach ($k in @('games', 'game_dirs', 'log_files', 'dump_dirs')) {
            if ($null -ne $c.$k) { $Cfg[$k] = @($c.$k | ForEach-Object { [string]$_ }) }
        }
        foreach ($k in @('max_dump_mb', 'restart_s')) {
            if ($null -ne $c.$k) { $Cfg[$k] = [int]$c.$k }
        }
    } catch { Fail 'config' "config.json is not readable: $($_.Exception.Message)" }
}
$Games = @($Cfg.games | ForEach-Object { $_.ToLowerInvariant() -replace '\.exe$', '' })

function Expand([string]$p) { [Environment]::ExpandEnvironmentVariables($p) }
function Get-Id([string]$prefix, [string]$path) {
    $sha = [System.Security.Cryptography.SHA1]::Create()
    $h = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($path.ToLowerInvariant()))
    $prefix + '-' + (($h[0..7] | ForEach-Object { $_.ToString('x2') }) -join '')
}
function Get-Time($d) { if ($d) { ([DateTimeOffset]$d).ToUnixTimeSeconds() } else { $null } }
function Get-ProcInfo($p) {
    $cpu = $null; $start = $null
    try { $cpu = [math]::Round($p.TotalProcessorTime.TotalSeconds, 1) } catch { }
    try { $start = Get-Time $p.StartTime } catch { }
    $n = $p.ProcessName.ToLowerInvariant()
    [ordered]@{
        name = $p.ProcessName; pid = $p.Id; mem_mb = [math]::Round($p.WorkingSet64 / 1MB, 1); cpu_s = $cpu
        start = $start; title = $p.MainWindowTitle; game = ($Games -contains $n)
        protected = (($Protected -contains $n) -or $p.Id -le 4 -or $p.Id -eq $PID)
    }
}

# ------------------------------------------------------------------ sources (logs and dumps): always rebuilt here,
# ModLab only ever sends an id, never a path
function Get-LogSources {
    $out = New-Object System.Collections.ArrayList
    $globs = @($Cfg.log_files | ForEach-Object { Expand $_ })
    foreach ($d in $Cfg.game_dirs) { $globs += (Join-Path (Expand $d) '*.log') }
    foreach ($g in $globs) {
        $files = @(Get-ChildItem -Path $g -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending |
                   Select-Object -First 10)
        foreach ($f in $files) {
            [void]$out.Add([ordered]@{ id = (Get-Id 'f' $f.FullName); kind = 'file'; label = $f.FullName
                                       size = $f.Length; mtime = (Get-Time $f.LastWriteTimeUtc); path = $f.FullName })
        }
    }
    if (Get-Command Get-WinEvent -ErrorAction SilentlyContinue) {
        foreach ($ln in @('Application', 'System')) {
            [void]$out.Add([ordered]@{ id = ('ev-' + $ln.ToLowerInvariant()); kind = 'events'
                                       label = "Windows $ln log (errors)"; size = $null; mtime = $null; path = $ln })
        }
    }
    , $out
}
function Get-DumpSources {
    $out = New-Object System.Collections.ArrayList
    foreach ($d in $Cfg.dump_dirs) {
        $files = @(Get-ChildItem -Path (Join-Path (Expand $d) '*.dmp') -File -ErrorAction SilentlyContinue |
                   Sort-Object LastWriteTime -Descending | Select-Object -First 30)
        foreach ($f in $files) {
            [void]$out.Add([ordered]@{ id = (Get-Id 'd' $f.FullName); name = $f.Name; folder = $f.DirectoryName
                                       size = $f.Length; mtime = (Get-Time $f.LastWriteTimeUtc); path = $f.FullName
                                       game = ($Games -contains (($f.Name -split '\.')[0]).ToLowerInvariant()) })
        }
    }
    , $out
}
function Find-Source($list, [string]$id) {
    foreach ($s in $list) { if ($s.id -eq $id) { return $s } }
    Fail 'not-found' "unknown id: $id"
}
function Open-Shared([string]$path) {
    New-Object System.IO.FileStream($path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read,
                                    ([System.IO.FileShare]::ReadWrite -bor [System.IO.FileShare]::Delete))
}

# ------------------------------------------------------------------ actions
function Invoke-Ping {
    Write-Json ([ordered]@{ ok = $true; agent_version = $AgentVersion; host = [Environment]::MachineName
                            user = [Environment]::UserName; ps = $PSVersionTable.PSVersion.ToString()
                            time = (Get-Time ([DateTime]::UtcNow)) })
}

function Invoke-Status {
    $os = $null; $boot = $null; $memTotal = $null; $memFree = $null
    try {
        $o = Get-CimInstance Win32_OperatingSystem
        $os = $o.Caption; $boot = Get-Time $o.LastBootUpTime.ToUniversalTime()
        $memTotal = [math]::Round($o.TotalVisibleMemorySize / 1MB, 1); $memFree = [math]::Round($o.FreePhysicalMemory / 1MB, 1)
    } catch {
        $os = [Environment]::OSVersion.VersionString
        try {
            $up = [double]((Get-Content '/proc/uptime') -split ' ')[0]
            $boot = (Get-Time ([DateTime]::UtcNow)) - [int64]$up
        } catch { }
    }
    $disks = @(Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Where-Object { $null -ne $_.Free } |
               ForEach-Object { [ordered]@{ name = $_.Name; free_gb = [math]::Round($_.Free / 1GB, 1)
                                            used_gb = [math]::Round($_.Used / 1GB, 1) } })
    $running = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $Games -contains $_.ProcessName.ToLowerInvariant() } |
                 ForEach-Object { Get-ProcInfo $_ })
    $pending = $false
    try { $pending = [bool](Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') } catch { }
    Write-Json ([ordered]@{ ok = $true; agent_version = $AgentVersion; host = [Environment]::MachineName
                            user = [Environment]::UserName; os = $os; boot = $boot; now = (Get-Time ([DateTime]::UtcNow))
                            mem_total_gb = $memTotal; mem_free_gb = $memFree; disks = $disks; games = $Cfg.games
                            running = $running; reboot_pending = $pending })
}

function Invoke-Processes {
    $all = @(Get-Process -ErrorAction SilentlyContinue)
    $top = @($all | Sort-Object WorkingSet64 -Descending | Select-Object -First 80)
    $top += @($all | Where-Object { ($Games -contains $_.ProcessName.ToLowerInvariant()) -and ($top -notcontains $_) })
    Write-Json ([ordered]@{ ok = $true; count = $all.Count; items = @($top | ForEach-Object { Get-ProcInfo $_ }) })
}

function Invoke-KillGame {
    $killed = New-Object System.Collections.ArrayList
    foreach ($g in $Games) {
        foreach ($p in @(Get-Process -Name $g -ErrorAction SilentlyContinue)) {
            try { Stop-Process -Id $p.Id -Force; [void]$killed.Add([ordered]@{ name = $p.ProcessName; pid = $p.Id }) }
            catch { Fail 'kill' "could not close $($p.ProcessName) ($($p.Id)): $($_.Exception.Message)" }
        }
    }
    $left = @()
    for ($i = 0; $i -lt 20; $i++) {
        $left = @($killed | Where-Object { Get-Process -Id $_.pid -ErrorAction SilentlyContinue })
        if ($left.Count -eq 0) { break }
        Start-Sleep -Milliseconds 250
    }
    $msg = if ($left.Count) { "still running after 5 s: " + (($left | ForEach-Object { $_.name }) -join ', ') }
           elseif ($killed.Count) { "closed: " + (($killed | ForEach-Object { $_.name }) -join ', ') } else { 'no game was running' }
    Write-Json ([ordered]@{ ok = ($left.Count -eq 0); killed = $killed; still_running = $left; message = $msg })
}

function Invoke-Kill([string]$arg) {
    $p = Get-Process -Id ([int]$arg) -ErrorAction SilentlyContinue
    if (-not $p) { Fail 'not-found' "no process with id $arg" }
    $info = Get-ProcInfo $p
    if ($info.protected) { Fail 'protected' "$($p.ProcessName) is a protected process" }
    try { Stop-Process -Id $p.Id -Force } catch { Fail 'kill' "could not close $($p.ProcessName): $($_.Exception.Message)" }
    Write-Json ([ordered]@{ ok = $true; killed = @([ordered]@{ name = $p.ProcessName; pid = $p.Id })
                            message = "closed: $($p.ProcessName)" })
}

function Invoke-Restart([bool]$cancel) {
    $exe = Join-Path $env:SystemRoot 'System32\shutdown.exe'
    if (-not $env:SystemRoot -or -not (Test-Path -LiteralPath $exe)) { Fail 'unsupported' 'shutdown.exe not found' }
    if ($cancel) {
        & $exe /a 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { Fail 'restart' "no restart to cancel (exit $LASTEXITCODE)" }
        Write-Json ([ordered]@{ ok = $true; message = 'restart cancelled' })
        return
    }
    $s = [math]::Max(5, [math]::Min(600, $Cfg.restart_s))
    & $exe /r /t $s /d p:0:0 /c 'ModLab: restart requested' 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail 'restart' "shutdown.exe failed (exit $LASTEXITCODE)" }
    Write-Json ([ordered]@{ ok = $true; in_s = $s; message = "restart in $s s" })
}

function Invoke-Logs {
    $l = Get-LogSources
    Write-Json ([ordered]@{ ok = $true; items = @($l | ForEach-Object { $o = [ordered]@{}; foreach ($k in $_.Keys) { if ($k -ne 'path') { $o[$k] = $_[$k] } }; $o }) })
}

function Invoke-Log([string]$id) {
    $s = Find-Source (Get-LogSources) $id
    if ($s.kind -eq 'events') {
        $lines = @()
        try {
            $ev = @(Get-WinEvent -FilterHashtable @{ LogName = $s.path; Level = 1, 2 } -MaxEvents 60 -ErrorAction Stop)
            $lines = @($ev | ForEach-Object {
                $m = ''
                try { $m = ($_.Message -replace '\s+', ' ') } catch { }
                if ($m.Length -gt 600) { $m = $m.Substring(0, 600) + '...' }
                '{0:yyyy-MM-dd HH:mm:ss}  {1}  {2}  {3}' -f $_.TimeCreated, $_.ProviderName, $_.Id, $m })
        } catch {
            if ($_.Exception.Message -notmatch 'No events were found') { Fail 'events' $_.Exception.Message }
        }
        Write-Json ([ordered]@{ ok = $true; id = $id; label = $s.label; truncated = $false; text = ($lines -join "`n") })
        return
    }
    $max = 512KB
    $fs = Open-Shared $s.path
    try {
        $len = $fs.Length
        $n = [int][math]::Min($len, $max)
        [void]$fs.Seek($len - $n, [System.IO.SeekOrigin]::Begin)
        $buf = New-Object byte[] $n
        $got = 0
        while ($got -lt $n) { $r = $fs.Read($buf, $got, $n - $got); if ($r -le 0) { break }; $got += $r }
    } finally { $fs.Dispose() }
    $enc = [System.Text.Encoding]::UTF8
    if ($got -ge 2 -and $buf[0] -eq 0xFF -and $buf[1] -eq 0xFE) { $enc = [System.Text.Encoding]::Unicode }
    elseif ($n -lt $len -and $got -ge 4 -and $buf[1] -eq 0 -and $buf[3] -eq 0) { $enc = [System.Text.Encoding]::Unicode }
    $text = $enc.GetString($buf, 0, $got)
    Write-Json ([ordered]@{ ok = $true; id = $id; label = $s.label; truncated = ($n -lt $len); size = $len; text = $text })
}

function Invoke-Dumps {
    $l = Get-DumpSources
    Write-Json ([ordered]@{ ok = $true; max_mb = $Cfg.max_dump_mb
                            items = @($l | ForEach-Object { $o = [ordered]@{}; foreach ($k in $_.Keys) { if ($k -ne 'path') { $o[$k] = $_[$k] } }; $o }) })
}

function Invoke-Dump([string]$id) {
    $s = Find-Source (Get-DumpSources) $id
    # only dumps of the configured games: a dump of a browser or a password manager holds secrets
    if (-not $s.game) { Fail 'not-game' "$($s.name) is not a crash dump of a game; only game dumps are sent" }
    if ($s.size -gt [int64]$Cfg.max_dump_mb * 1MB) { Fail 'too-big' "$($s.name) is larger than $($Cfg.max_dump_mb) MB" }
    $fs = Open-Shared $s.path
    try {
        $len = $fs.Length
        Write-Json ([ordered]@{ ok = $true; id = $id; name = $s.name; size = $len })
        $buf = New-Object byte[] (3 * 262144)
        $out = [Console]::Out
        $left = $len
        while ($left -gt 0) {
            $want = [int][math]::Min($buf.Length, $left)
            $got = 0
            while ($got -lt $want) { $r = $fs.Read($buf, $got, $want - $got); if ($r -le 0) { break }; $got += $r }
            if ($got -le 0) { break }
            $out.Write([Convert]::ToBase64String($buf, 0, $got)); $out.Write("`n")
            $left -= $got
        }
        $out.Flush()
    } finally { $fs.Dispose() }
}

# ------------------------------------------------------------------ AI worker switch
# C:\ProgramData\ModLab\aiworker; next to the agent when there is no ProgramData (tests on Linux)
$AiRoot = if ($env:ProgramData) { Join-Path (Join-Path $env:ProgramData 'ModLab') 'aiworker' } else { Join-Path $Here 'aiworker' }
function Read-AiMode {
    $m = [ordered]@{ mode = 'idle'; hours = '' }
    try {
        $o = Get-Content -Raw -LiteralPath (Join-Path $AiRoot 'mode.json') | ConvertFrom-Json
        if ($o.mode) { $m.mode = [string]$o.mode }
        if ($null -ne $o.hours) { $m.hours = [string]$o.hours }
    } catch { }
    $m
}
function Invoke-AiWorker {
    $installed = Test-Path -LiteralPath (Join-Path $AiRoot 'modlab-aiworker.ps1')
    $state = $null
    try { $state = Get-Content -Raw -LiteralPath (Join-Path (Join-Path $AiRoot 'tmp') 'state.json') | ConvertFrom-Json } catch { }
    $task = $null
    try { $t = Get-ScheduledTask -TaskName 'ModLab AI worker' -ErrorAction Stop; $task = [string]$t.State } catch { }
    $m = Read-AiMode
    Write-Json ([ordered]@{ ok = $true; installed = $installed; mode = $m.mode; hours = $m.hours; task = $task
                            state = $state; now = (Get-Time ([DateTime]::UtcNow)) })
}
function Set-AiMode([string]$key, [string]$value) {
    if (-not (Test-Path -LiteralPath (Join-Path $AiRoot 'modlab-aiworker.ps1'))) { Fail 'not-found' 'the AI worker is not installed (install-aiworker.bat)' }
    $m = Read-AiMode
    $m[$key] = $value
    $f = Join-Path $AiRoot 'mode.json'
    try { [IO.File]::WriteAllText($f, ($m | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding $false)) }
    catch { Fail 'error' "cannot write mode.json: $($_.Exception.Message)" }
    Write-Json ([ordered]@{ ok = $true; mode = $m.mode; hours = $m.hours; message = "$key = $value" })
}

# ------------------------------------------------------------------ request
$cmd = [string]$env:SSH_ORIGINAL_COMMAND
if (-not $cmd.Trim()) { try { $cmd = [string][Console]::In.ReadLine() } catch { $cmd = '' } }
$cmd = $cmd.Trim()
if ($cmd.Length -gt 100) { Fail 'bad-request' 'request too long' }
$parts = @($cmd -split '\s+' | Where-Object { $_ -ne '' })
if ($parts.Count -lt 1 -or $parts.Count -gt 2) { Fail 'bad-request' 'expected one action and at most one argument' }
$action = $parts[0]
$arg = if ($parts.Count -eq 2) { $parts[1] } else { '' }
$needs = @{ 'log' = '^[a-z0-9-]{1,40}$'; 'dump' = '^[a-z0-9-]{1,40}$'; 'kill' = '^[1-9][0-9]{0,6}$'
           'aiworker-mode' = '^(off|idle|always)$'; 'aiworker-hours' = '^(all|([01][0-9]|2[0-3])-([01][0-9]|2[0-3]))$' }
$plain = @('ping', 'status', 'processes', 'logs', 'dumps', 'kill-game', 'restart', 'restart-cancel', 'aiworker')
if ($needs.ContainsKey($action)) {
    if ($arg -cnotmatch $needs[$action]) { Fail 'bad-request' "invalid argument for $action" }
} elseif ($plain -ccontains $action) {
    if ($arg) { Fail 'bad-request' "$action takes no argument" }
} else {
    Fail 'unknown-action' "unknown action: $action"
}

try {
    switch -CaseSensitive ($action) {
        'ping'           { Invoke-Ping }
        'status'         { Invoke-Status }
        'processes'      { Invoke-Processes }
        'kill-game'      { Invoke-KillGame }
        'kill'           { Invoke-Kill $arg }
        'restart'        { Invoke-Restart $false }
        'restart-cancel' { Invoke-Restart $true }
        'logs'           { Invoke-Logs }
        'log'            { Invoke-Log $arg }
        'dumps'          { Invoke-Dumps }
        'dump'           { Invoke-Dump $arg }
        'aiworker'       { Invoke-AiWorker }
        'aiworker-mode'  { Set-AiMode 'mode' $arg }
        'aiworker-hours' { Set-AiMode 'hours' $(if ($arg -eq 'all') { '' } else { $arg }) }
    }
} catch {
    Fail 'error' $_.Exception.Message
}
exit 0
