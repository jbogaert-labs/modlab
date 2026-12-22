# ModLab - one-line install / update for Windows (PowerShell 5.1 or 7)
#   irm https://docs.jbogaert.be/modlab/install.ps1 | iex
# Running the same command again updates ModLab: the existing .env (your secrets) is never overwritten.
#
# Options (environment variables, set before running):
#   $env:NONINTERACTIVE = '1'      never ask; install Docker Desktop automatically if it is missing
#   $env:MODLAB_DIR = 'D:\modlab'  install folder (default %USERPROFILE%\modlab)
#   $env:MODLAB_PORT = '8000'      web port (only used when .env is created)
#   $env:MODLAB_HTTPS = '1'        ModLab gets an https address through a reverse proxy (only used when .env is created)
#   $env:MODLAB_BRANCH = '...'     branch or tag of jbogaert-labs/modlab to take compose.yaml from
#                                  (default: the latest release, so compose.yaml matches a published version)
#   $env:MODLAB_COMPOSE_URL = ...  take compose.yaml from another URL (testing)
#
# Everything runs inside one script block, so an error never closes your PowerShell window.

& {
    $ErrorActionPreference = 'Stop'
    Set-StrictMode -Version 2.0
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $Repo    = 'modlab'
    $Org     = 'jbogaert-labs'
    $Branch  = if ($env:MODLAB_BRANCH) { $env:MODLAB_BRANCH } else {
        # compose.yaml from the latest release, not from the moving main branch
        try {
            $rel = Invoke-RestMethod -UseBasicParsing -Uri "https://api.github.com/repos/$Org/$Repo/releases/latest" -TimeoutSec 20
            if ($rel.tag_name -match '^[A-Za-z0-9._-]+$') { $rel.tag_name } else { 'main' }
        } catch { Write-Warning 'Could not read the latest release; using compose.yaml from main.'; 'main' }
    }
    $Dir     = if ($env:MODLAB_DIR) { $env:MODLAB_DIR } else { Join-Path $env:USERPROFILE $Repo }
    $Port    = if ($env:MODLAB_PORT) { $env:MODLAB_PORT } else { '8000' }
    $DocsUrl = "https://docs.jbogaert.be/$Repo/"
    $ComposeUrl = if ($env:MODLAB_COMPOSE_URL) { $env:MODLAB_COMPOSE_URL } else { "https://raw.githubusercontent.com/$Org/$Repo/$Branch/compose.yaml" }
    $NonInteractive = ($env:NONINTERACTIVE -eq '1')

    # Requirements "without optional parts" (same values as the first table in README.md and docs/install.md).
    # ModLab itself needs ~190 MB RAM at rest and up to 0.5 GB more while it analyses a long recording; Windows needs more because Docker Desktop runs a WSL 2 virtual machine.
    # Local AI on the same PC: see "With everything" (8 GB minimum, 16 GB recommended).
    $MinCpus = 2;     $RecCpus = 4
    $MinRamGB = 4;    $RecRamGB = 8
    $MinDiskGB = 5;   $RecDiskGB = 20

    function Info($m) { Write-Host "==> $m" -ForegroundColor Cyan }
    function Ok($m)   { Write-Host " v  $m" -ForegroundColor Green }
    function Warn($m) { Write-Host " !  $m" -ForegroundColor Yellow }
    function Fail($m) { throw $m }
    function AskYes($q) {
        if ($NonInteractive) { return $true }
        $a = Read-Host "$q [Y/n]"
        return ($a -eq '' -or $a -match '^(y|yes|j|ja)$')
    }
    # run a native command without PowerShell turning its stderr into errors; returns the exit code
    function Native([scriptblock]$cmd) {
        $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        try { & $cmd *> $null; return $LASTEXITCODE } catch { return 1 } finally { $ErrorActionPreference = $old }
    }
    function RandomBytes([int]$n) {
        $b = New-Object byte[] $n
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($b) } finally { $rng.Dispose() }
        return ,$b
    }
    function FernetKey { [Convert]::ToBase64String((RandomBytes 32)).Replace('+', '-').Replace('/', '_') }
    # time zone of this PC as an IANA name (Europe/Brussels); UTC when it cannot be read
    function LocalTz {
        $z = $null
        try {   # PowerShell 7
            $iana = ''
            if ([TimeZoneInfo]::TryConvertWindowsIdToIanaId([TimeZoneInfo]::Local.Id, [ref]$iana)) { $z = $iana }
            elseif ([TimeZoneInfo]::Local.HasIanaId) { $z = [TimeZoneInfo]::Local.Id }
        } catch { $z = $null }
        if (-not $z) {
            try {   # Windows PowerShell 5.1
                $null = [Windows.Globalization.Calendar, Windows.Globalization, ContentType = WindowsRuntime]
                $z = (New-Object Windows.Globalization.Calendar).GetTimeZone()
            } catch { $z = $null }
        }
        if ($z -match '^[A-Za-z][A-Za-z0-9_+/-]*$') { return $z }
        return 'Etc/UTC'
    }
    # The installed compose.yaml has no build: section, because there is no source code in the install folder. With it,
    # Compose answers a failed download with "must be built from source", which cannot work there.
    function RemoveBuild([string]$text) {
        $skip = $false
        $keep = foreach ($line in ($text -split "`r?`n")) {
            if ($line -match '^    build:') { $skip = $true; continue }
            if ($skip -and $line -match '^     ') { continue }
            $skip = $false
            $line
        }
        return ($keep -join "`n")
    }
    function RandomHex([int]$n) { -join ((RandomBytes $n) | ForEach-Object { $_.ToString('x2') }) }

    try {
        Write-Host "ModLab installer  ($DocsUrl)" -ForegroundColor White

        # 1. CPU
        $arch = $env:PROCESSOR_ARCHITECTURE
        if ($arch -ne 'AMD64' -and $arch -ne 'ARM64') { Fail "CPU architecture $arch is not supported (64-bit x86 or ARM needed)." }
        $cpus = [Environment]::ProcessorCount
        if ($cpus -lt $MinCpus) { Fail "$cpus CPU core(s); ModLab needs at least $MinCpus." }
        if ($cpus -lt $RecCpus) { Warn "$cpus CPU cores; $RecCpus or more recommended." }
        Ok "CPU: $arch, $cpus cores"

        # 2. RAM (reported total is a bit below the nominal size, so allow 10% margin)
        $ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
        if ($ramGB -lt ($MinRamGB * 0.9)) { Fail "$ramGB GB RAM; ModLab with Docker Desktop needs at least $MinRamGB GB." }
        if ($ramGB -lt ($RecRamGB * 0.9)) { Warn "$ramGB GB RAM; $RecRamGB GB recommended (local AI on this PC: 16 GB)." }
        Ok "RAM: $ramGB GB"

        # 3. Free disk space on the drive of the install folder
        $drive = (Split-Path -Qualifier ([IO.Path]::GetFullPath($Dir))).TrimEnd(':')
        $freeGB = [math]::Floor((Get-PSDrive -Name $drive -PSProvider FileSystem).Free / 1GB)
        if ($freeGB -lt $MinDiskGB) { Fail "Drive ${drive}: $freeGB GB free; at least $MinDiskGB GB needed." }
        if ($freeGB -lt $RecDiskGB) { Warn "Drive ${drive}: $freeGB GB free; $RecDiskGB GB recommended." }
        Ok "Disk ${drive}: $freeGB GB free"

        # 4. Docker Desktop
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
            Warn 'Docker Desktop is not installed (it needs WSL 2; the installer sets that up).'
            if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
                Fail 'winget is missing. Install Docker Desktop from https://www.docker.com/products/docker-desktop/ and run this command again.'
            }
            if (AskYes 'Install Docker Desktop now with winget?') {
                Info 'Installing Docker Desktop (winget install -e --id Docker.DockerDesktop)...'
                $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
                winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements
                $ErrorActionPreference = $old
                Write-Host ''
                Warn 'Docker Desktop is installed. Restart Windows if it asks, start Docker Desktop once and wait until it says "Engine running".'
                Warn 'Then open a NEW PowerShell window and run the same command again:'
                Write-Host "    irm $($DocsUrl)install.ps1 | iex"
                return
            }
            Fail 'Docker Desktop is needed. Install it and run this command again.'
        }
        if ((Native { docker info }) -ne 0) {
            Fail 'Docker is installed but not running. Start Docker Desktop, wait until it says "Engine running", then run this command again.'
        }
        Ok 'Docker is running'

        # 5. Compose v2
        if ((Native { docker compose version }) -ne 0) {
            Fail "Docker Compose v2 ('docker compose') is missing. Update Docker Desktop and run this command again."
        }
        Ok 'Docker Compose v2'

        # 6. compose.yaml
        Info "Getting compose.yaml from $Org/$Repo ($Branch) into $Dir"
        New-Item -ItemType Directory -Force -Path (Join-Path $Dir 'data') | Out-Null
        $composeFile = Join-Path $Dir 'compose.yaml'
        $yaml = (Invoke-WebRequest -UseBasicParsing -Uri $ComposeUrl).Content
        if ($yaml -is [byte[]]) { $yaml = [Text.Encoding]::UTF8.GetString($yaml) }
        if ($yaml -notmatch '(?m)^services:') { Fail "Downloaded compose.yaml is not valid ($ComposeUrl)." }
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($composeFile, (RemoveBuild $yaml), $utf8)

        # 7. .env with random secrets - never overwrite an existing one
        $envFile = Join-Path $Dir '.env'
        if (Test-Path $envFile) {
            Ok 'Existing .env kept (update)'
        } else {
            Info 'Creating .env with random secrets'
            $lines = @(
                "# ModLab settings - created by install.ps1 on $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd')). Keep this file private.",
                "MODLAB_PORT=$Port",
                'MODLAB_TAG=latest',
                '# encrypts stored API keys; keep it with your backups of the data folder',
                "MODLAB_SECRET_KEY=$(FernetKey)",
                '# shared secret between ModLab and the optional AI worker (use the same value as AI_WORKER_TOKEN there)',
                "MODLAB_AI_WORKER_TOKEN=$(RandomHex 32)",
                '# 1 = behind a reverse proxy with HTTPS: the login cookie is only sent over HTTPS',
                "MODLAB_COOKIE_SECURE=$(if ($env:MODLAB_HTTPS -eq '1') { '1' })",
                '# optional',
                'FREESOUND_API_KEY=',
                'MODLAB_OLLAMA_URL=http://host.docker.internal:11434',
                'MODLAB_AI_WORKER_URL=',
                "TZ=$(LocalTz)"
            )
            [IO.File]::WriteAllText($envFile, (($lines -join "`n") + "`n"), $utf8)
            # only the current user may read it (like chmod 600)
            if (Get-Command icacls.exe -ErrorAction SilentlyContinue) {
                Native { icacls.exe $envFile /inheritance:r /grant:r "$($env:USERNAME):(R,W)" } | Out-Null
            }
            Ok '.env created (readable by you only)'
        }

        # 8. Pull and start
        Info 'Pulling the image and starting ModLab'
        Push-Location $Dir
        try {
            $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
            docker compose pull
            if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = $old; Fail 'Could not download the ModLab image from ghcr.io (see above). Check the internet connection and run this command again.' }
            docker compose up -d
            if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = $old; Fail 'docker compose up failed (see above).' }
            $ErrorActionPreference = $old
        } finally { Pop-Location }

        $portNow = $Port
        $m = Select-String -Path $envFile -Pattern '^MODLAB_PORT=(\d+)' | Select-Object -Last 1
        if ($m) { $portNow = $m.Matches[0].Groups[1].Value }
        $url = "http://localhost:$portNow/"

        # Wait until ModLab itself answers; a started container alone does not mean that the app works. Any answer below
        # 500 counts: with MODLAB_ALLOWED_HOSTS set, ModLab answers 4xx to this address.
        Info 'Waiting until ModLab answers'
        $wait = 120
        if ($env:MODLAB_WAIT) { $wait = [int]$env:MODLAB_WAIT }
        $healthy = $false
        $end = (Get-Date).AddSeconds($wait)
        while (-not $healthy -and (Get-Date) -lt $end) {
            $code = 0
            try { $code = [int](Invoke-WebRequest -Uri "http://127.0.0.1:$portNow/login.html" -UseBasicParsing -TimeoutSec 3).StatusCode }
            catch { if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode } }
            if ($code -ge 200 -and $code -lt 500) { $healthy = $true } else { Start-Sleep -Seconds 1 }
        }
        if (-not $healthy) {
            Fail "ModLab was started but does not answer on port $portNow. See what is wrong with: cd '$Dir'; docker compose logs --tail 50 modlab"
        }

        # The first visit asks for a one-time setup code, which ModLab writes when it starts without an account
        $codeFile = Join-Path $Dir 'data\auth\setup-code.txt'
        $stateFile = Join-Path $Dir 'data\auth\state.json'
        $setupCode = ''
        if (-not (Select-String -Path $envFile -Pattern '^MODLAB_AUTH=.?off' -Quiet)) {
            $hasUser = $false
            foreach ($i in 1..5) {
                try { $hasUser = [bool](Select-String -Path $stateFile -Pattern '"users": \{$' -Quiet -ErrorAction Stop) } catch { $hasUser = $false }
                if ($hasUser) { break }
                try { $setupCode = ([IO.File]::ReadAllText($codeFile)).Trim() } catch { $setupCode = '' }
                if ($setupCode) { break }
                Start-Sleep -Seconds 1
            }
            if (-not $hasUser -and -not $setupCode) { $setupCode = 'unknown' }
        }

        Write-Host ''
        Ok 'ModLab is running.'
        Write-Host "   Open:   $url"
        if ($setupCode -eq 'unknown') {
            Write-Host "   Setup code: not there yet. In a minute, run: cd '$Dir'; docker compose logs modlab | Select-String 'Setup code'"
        } elseif ($setupCode) {
            Write-Host "   Setup code: $setupCode  (asked on the first visit)" -ForegroundColor White
        }
        if ($setupCode) {
            Write-Host '   You also need an authenticator app on your phone, such as Aegis or Google Authenticator.'
        }
        Write-Host "   Docs:   $DocsUrl"
        Write-Host "   Folder: $Dir  (update: run the same command again)"
        Write-Host '   Next:   share your game folder over SMB and add it in ModLab (see the docs).'
        Write-Host '   Tip:    local AI and the game share the same VRAM - pause the AI in ModLab while you play.'
        if (-not $NonInteractive) { Start-Process $url }
    } catch {
        Write-Host ''
        Write-Host " x  $($_.Exception.Message)" -ForegroundColor Red
        Write-Host "    Help: $DocsUrl" -ForegroundColor Red
    }
}
