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
    if ($Cfg.physics -and $Cfg.physics -notmatch '^[A-Za-z0-9_]{1,64}$') { throw "ongeldige naam in vehicle.json" }
    foreach ($f in @($Cfg.fbx) + @($Cfg.fbx_alt | Where-Object { $_ })) {
        if ($f -notmatch '^[A-Za-z0-9_.-]{1,64}\.fbx$') { throw "ongeldig fbx-bestand in vehicle.json" }
    }
}

# Unreal Engine 4.26 zoeken: gedeelde functie Find-UE (zelfde als het hulpje en install-helper)
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$FindUE = Join-Path $Here "find-ue.ps1"
if (-not (Test-Path -LiteralPath $FindUE)) { $FindUE = Join-Path $Kit "find-ue.ps1" }

try {
    Assert-Cfg
    if (-not (Test-Path -LiteralPath $FindUE)) { throw "find-ue.ps1 ontbreekt naast cook.ps1: maak de cookset opnieuw of zet het hulpje opnieuw op de pc" }
    . $FindUE
    Write-Host "ModLab: Unreal Engine 4.26 zoeken:"
    $UE = Find-UE
    Write-UESearch
    if (-not $UE) {
        Write-Host "ModLab: staat Unreal Engine 4.26 in een andere map, zet dan UE4_ROOT, bv. in PowerShell:"
        Write-Host "  [Environment]::SetEnvironmentVariable('UE4_ROOT', 'C:\Users\<naam>\Epic Games\UE_4.26', 'User')"
        throw "Unreal Engine 4.26 niet gevonden. Gezocht op de plekken in out\cook.log. Installeer hem via de Epic Games Launcher, of zet UE4_ROOT op de map met Engine\Binaries\Win64\UE4Editor-Cmd.exe en dubbelklik install-helper.bat opnieuw om het hulpje te herstarten."
    }
    $Editor = Join-Path $UE "Engine\Binaries\Win64\UE4Editor-Cmd.exe"
    $Pak = Join-Path $UE "Engine\Binaries\Win64\UnrealPak.exe"
    if (-not (Test-Path -LiteralPath $Pak)) { throw "UnrealPak.exe niet gevonden in $UE\Engine\Binaries\Win64: is Unreal Engine 4.26 volledig geinstalleerd?" }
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
    # skelet en PhysicsAsset NIET in de pak: de game houdt zijn eigen (de animaties en de rijphysica van de motor zijn
    # op het originele skelet gebouwd; een nieuw skelet laat de game vastlopen bij het spawnen). Het model gebruikt
    # dezelfde botten en verwijst naar dezelfde paden, dus het past op het originele skelet.
    $Skip = @($Cfg.skeleton, $Cfg.physics, "$($Cfg.mesh)_Skeleton", "$($Cfg.mesh)_PhysicsAsset") | Where-Object { $_ }
    Write-Host "ModLab: gecookte bestanden in $Src :"
    Get-ChildItem -Path $Src -Recurse -File | ForEach-Object { Write-Host ("  " + $_.FullName.Substring($Src.Length).TrimStart("\") + "  " + $_.Length) }
    $Lines = foreach ($f in Get-ChildItem -Path $Src -Recurse -File) {
        $stem = [IO.Path]::GetFileNameWithoutExtension($f.Name)
        if ($Skip -contains $stem -or $stem -match '_(Skeleton|PhysicsAsset)$') { Write-Host "ModLab: niet in de pak (origineel blijft): $($f.Name)"; continue }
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
