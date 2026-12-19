# ModLab: GTA V-auto cooken voor GTA Trilogy DE met Unreal Engine 4.26 (Windows).
#
# Gebruik: dubbelklik cook.bat in deze map (die start dit script). Nodig: Unreal Engine 4.26 (gratis via de Epic
# Games Launcher). ModLab heeft deze map klaargezet; hier gebeurt alleen:
#   1. de editor zonder scherm: model, texturen en materialen importeren (modlab\cook_vehicle.py);
#   2. cooken voor Windows (WindowsNoEditor, unversioned, zoals de game);
#   3. met UnrealPak een pak maken van alleen de bestanden van deze auto -> out\<naam>_P.pak;
#   4. ModLab ziet de pak in out\ en installeert hem (met back-up) bij GTA V-automod.
# Het log staat in out\cook.log. Er wordt niets in de game zelf veranderd.
# Het ModLab-hulpje (helper\modlab-helper.ps1) start dit script met -Kit <werkmap> -Out <out-map van de cookset>.
param([string]$Kit = "", [string]$Out = "")
$ErrorActionPreference = "Stop"
if (-not $Kit) { $Kit = Split-Path -Parent $MyInvocation.MyCommand.Path }
if (-not $Out) { $Out = Join-Path $Kit "out" }
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$Log = Join-Path $Out "cook.log"
Start-Transcript -Path $Log -Force | Out-Null
$Cfg = Get-Content (Join-Path $Kit "modlab\vehicle.json") -Raw | ConvertFrom-Json
# vehicle.json komt van de gedeelde map: alleen veilige paden en namen aanvaarden
function Assert-Cfg {
    if ($Cfg.content_dir -notmatch '^/Game/[A-Za-z0-9_/]+$') { throw "ongeldige content_dir in vehicle.json" }
    if ($Cfg.material_dir -and $Cfg.material_dir -notmatch '^/Game/[A-Za-z0-9_/]+$') { throw "ongeldige material_dir in vehicle.json" }
    if ($Cfg.pak_name -notmatch '^[A-Za-z0-9_.-]{1,80}\.pak$') { throw "ongeldige pak_name in vehicle.json" }
    foreach ($n in @($Cfg.mesh, $Cfg.skeleton)) { if ($n -notmatch '^[A-Za-z0-9_]{1,64}$') { throw "ongeldige naam in vehicle.json" } }
    if ($Cfg.fbx -notmatch '^[A-Za-z0-9_.-]{1,64}\.fbx$') { throw "ongeldig fbx-bestand in vehicle.json" }
}

function Find-UE {
    if ($env:UE4_ROOT -and (Test-Path (Join-Path $env:UE4_ROOT "Engine\Binaries\Win64\UE4Editor-Cmd.exe"))) { return $env:UE4_ROOT }
    foreach ($key in @("HKLM:\SOFTWARE\EpicGames\Unreal Engine\4.26", "HKLM:\SOFTWARE\WOW6432Node\EpicGames\Unreal Engine\4.26")) {
        try { $d = (Get-ItemProperty -Path $key -ErrorAction Stop).InstalledDirectory; if ($d -and (Test-Path $d)) { return $d } } catch {}
    }
    foreach ($d in @("C:\Program Files\Epic Games\UE_4.26", "D:\Epic Games\UE_4.26", "C:\Epic Games\UE_4.26")) {
        if (Test-Path (Join-Path $d "Engine\Binaries\Win64\UE4Editor-Cmd.exe")) { return $d }
    }
    return $null
}

try {
    Assert-Cfg
    $UE = Find-UE
    if (-not $UE) { throw "Unreal Engine 4.26 niet gevonden. Installeer hem via de Epic Games Launcher, of zet UE4_ROOT op de map (bv. C:\Program Files\Epic Games\UE_4.26)." }
    $Editor = Join-Path $UE "Engine\Binaries\Win64\UE4Editor-Cmd.exe"
    $Pak = Join-Path $UE "Engine\Binaries\Win64\UnrealPak.exe"
    $Project = Join-Path $Kit "Gameface.uproject"
    Write-Host "ModLab: Unreal Engine in $UE"

    Write-Host "ModLab: stap 1/3 - importeren"
    & $Editor $Project -run=pythonscript "-script=$(Join-Path $Kit 'modlab\cook_vehicle.py')" -unattended -nosplash -nop4 -stdout -NoLogTimes
    if ($LASTEXITCODE -ne 0) { throw "importeren mislukt (exitcode $LASTEXITCODE)" }

    Write-Host "ModLab: stap 2/3 - cooken (de eerste keer duurt het compileren van de shaders even)"
    & $Editor $Project -run=cook -targetplatform=WindowsNoEditor -unversioned -cookall -unattended -nosplash -nop4 -stdout -NoLogTimes
    if ($LASTEXITCODE -ne 0) { throw "cooken mislukt (exitcode $LASTEXITCODE)" }

    Write-Host "ModLab: stap 3/3 - pak maken"
    $Cooked = Join-Path $Kit "Saved\Cooked\WindowsNoEditor\Gameface\Content"
    $Rel = $Cfg.content_dir -replace "^/Game/", ""
    $Src = Join-Path $Cooked ($Rel -replace "/", "\")
    if (-not (Test-Path $Src)) { throw "gecookte bestanden niet gevonden in $Src" }
    $List = Join-Path $Out "files.txt"
    $Lines = foreach ($f in Get-ChildItem -Path $Src -Recurse -File) {
        $inner = $f.FullName.Substring($Cooked.Length).TrimStart("\") -replace "\\", "/"
        '"{0}" "../../../Gameface/Content/{1}"' -f $f.FullName, $inner
    }
    if (-not $Lines) { throw "geen gecookte bestanden voor deze auto" }
    $Lines | Set-Content -Path $List -Encoding UTF8
    $Target = Join-Path $Out $Cfg.pak_name
    & $Pak $Target "-create=$List"
    if ($LASTEXITCODE -ne 0) { throw "UnrealPak mislukt (exitcode $LASTEXITCODE)" }
    Set-Content -Path (Join-Path $Out "done.txt") -Value ("ok`t" + (Get-Date -Format s) + "`t" + $Cfg.pak_name)
    Write-Host "ModLab: klaar: $Target. Installeer hem nu in ModLab (GTA V-automod, 'Gecookte pak installeren')."
}
catch {
    Set-Content -Path (Join-Path $Out "done.txt") -Value ("error`t" + (Get-Date -Format s) + "`t" + $_.Exception.Message)
    Write-Host "ModLab: MISLUKT: $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    Stop-Transcript | Out-Null
}
