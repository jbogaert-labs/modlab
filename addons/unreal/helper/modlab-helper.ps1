# ModLab-hulpje voor GTA Trilogy DE (Windows): cookt auto's voor de GTA V-automod zonder dat je iets hoeft te klikken.
#
# Draait verborgen op de achtergrond (gestart bij het aanmelden via een snelkoppeling in de map Opstarten, die
# install-helper.bat eenmalig maakt). Elke 5 seconden:
#   - schrijft het in <game>\ModLab-cook\helper.txt dat het actief is (versie, tijd, waar Unreal 4.26 staat, of
#     bij niet gevonden: waar gezocht is); zo ziet ModLab of het hulpje draait;
#   - kijkt het of ModLab in <game>\ModLab-cook\<auto>\ een request.txt gezet heeft. Dan:
#       1. request.txt weg, out\state.txt = bezig;
#       2. een werkmap in %LOCALAPPDATA%\ModLab\work maken uit de EIGEN kopie van het projectsjabloon en de scripts
#          (geïnstalleerd in %LOCALAPPDATA%\ModLab\helper), en daar alleen de gegevens uit de cookset bij zetten:
#          modlab\*.fbx, modlab\*.json en modlab\textures\*.png;
#       3. het eigen cook.ps1 draaien (importeren, cooken, pak maken); log en resultaat komen in out\ van de cookset.
# Veiligheid: er wordt nooit een script of project uit de gedeelde map uitgevoerd, alleen de eigen geïnstalleerde
# kopie; de namen uit de gedeelde map worden gecontroleerd. Stoppen: uninstall-helper.bat.
param([Parameter(Mandatory = $true)][string]$Root)

$ErrorActionPreference = "Continue"
$Version = "2"
$Me = Split-Path -Parent $MyInvocation.MyCommand.Path
$Template = Join-Path $Me "template"
$WorkRoot = Join-Path $env:LOCALAPPDATA "ModLab\work"

# maar één hulpje tegelijk
$created = $false
$mutex = New-Object System.Threading.Mutex($true, "Local\ModLabHelper", [ref]$created)
if (-not $created) { exit 0 }

# Unreal Engine 4.26 zoeken: gedeelde functie Find-UE uit de eigen kopie van find-ue.ps1 (ook gebruikt door cook.ps1
# en install-helper). Gevonden pad wordt elke ronde alleen nagekeken; niet gevonden: om de 30 s opnieuw zoeken.
. (Join-Path $Template "find-ue.ps1")
$script:UECache = ""
$script:UENext = [DateTime]::MinValue
function Get-UECached {
    if ($script:UECache -and (Test-UERoot $script:UECache)) { return $script:UECache }
    if ((Get-Date) -lt $script:UENext) { return "" }
    $script:UECache = Find-UE
    if ($script:UECache) { Save-UERoot $script:UECache }
    $script:UENext = (Get-Date).AddSeconds(30)
    return $script:UECache
}

function Write-Text([string]$Path, [string]$Text) {
    try { [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false))) } catch {}
}

function Copy-Data([string]$From, [string]$To) {
    # alleen gegevens: fbx, json en png; geen scripts
    New-Item -ItemType Directory -Force -Path (Join-Path $To "textures") | Out-Null
    Get-ChildItem -Path $From -File | Where-Object { $_.Extension -in ".fbx", ".json" } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $To $_.Name) -Force
    }
    $tex = Join-Path $From "textures"
    if (Test-Path $tex) {
        Get-ChildItem -Path $tex -File -Filter *.png | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $To ("textures\" + $_.Name)) -Force
        }
    }
}

function Invoke-Cook([System.IO.DirectoryInfo]$Kit, [string]$GameName) {
    $name = $Kit.Name
    if ($name -notmatch '^[a-z0-9_]{1,32}$') { return }
    $out = Join-Path $Kit.FullName "out"
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    Remove-Item -LiteralPath (Join-Path $Kit.FullName "request.txt") -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $out "done.txt") -Force -ErrorAction SilentlyContinue
    Write-Text (Join-Path $out "state.txt") ("running`t" + (Get-Date -Format s))
    $safeGame = ($GameName -replace '[^A-Za-z0-9]', '')
    $work = Join-Path $WorkRoot ($safeGame + "\" + $name)
    try {
        if (Test-Path $work) { Remove-Item -LiteralPath $work -Recurse -Force }
        New-Item -ItemType Directory -Force -Path $work | Out-Null
        Copy-Item -Path (Join-Path $Template "*") -Destination $work -Recurse -Force
        Copy-Data (Join-Path $Kit.FullName "modlab") (Join-Path $work "modlab")
        Copy-Item -LiteralPath (Join-Path $Template "cook_vehicle.py") -Destination (Join-Path $work "modlab\cook_vehicle.py") -Force
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Template "cook.ps1") -Kit $work -Out $out
    }
    catch {
        Write-Text (Join-Path $out "done.txt") ("error`t" + (Get-Date -Format s) + "`t" + $_.Exception.Message)
    }
    finally {
        Write-Text (Join-Path $out "state.txt") ("idle`t" + (Get-Date -Format s))
    }
}

while ($true) {
    $ue = Get-UECached
    # niet gevonden: de geprobeerde plekken mee in helper.txt, zodat ModLab kan tonen waar gezocht is
    $tried = if ($ue) { "" } else { "tried`t" + (($script:UESearch | ForEach-Object { $_ -replace "[`t`r`n]", " " }) -join " | ") + "`n" }
    foreach ($game in (Get-ChildItem -Path $Root -Directory -ErrorAction SilentlyContinue)) {
        $cook = Join-Path $game.FullName "ModLab-cook"
        if (-not (Test-Path $cook)) { continue }
        Write-Text (Join-Path $cook "helper.txt") ("version`t$Version`nseen`t" + (Get-Date).ToUniversalTime().ToString("s") + "Z`nue`t$ue`n" + $tried)
        foreach ($kit in (Get-ChildItem -Path $cook -Directory -ErrorAction SilentlyContinue)) {
            if ($kit.Name -eq "_helper") { continue }
            if (Test-Path (Join-Path $kit.FullName "request.txt")) { Invoke-Cook $kit $game.Name }
        }
    }
    Start-Sleep -Seconds 5
}
