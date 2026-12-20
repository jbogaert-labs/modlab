# ModLab: Unreal Engine 4.26 zoeken op Windows. Gedeeld door cook.ps1, het hulpje (modlab-helper.ps1) en
# install-helper.ps1; die laden dit bestand met ". find-ue.ps1" (dot-source).
#
# Find-UE geeft de map van UE 4.26 terug (bv. C:\Users\<naam>\Epic Games\UE_4.26) of "" als hij niet gevonden is.
# Elke geprobeerde plek komt in $script:UESearch ("plek -> resultaat"), zodat een fout kan zeggen waar gezocht is.
# Volgorde:
#   1. UE4_ROOT (dit proces, en ook de User- en Machine-variabele: een hulpje dat al draaide ziet die anders niet);
#   2. het pad dat install-helper bewaard heeft: %LOCALAPPDATA%\ModLab\helper\ue-root.txt;
#   3. register: HKLM en HKCU \SOFTWARE\EpicGames\Unreal Engine\4.26 (InstalledDirectory), 64- en 32-bit weergave;
#   4. de lijst van de Epic Games Launcher: %ProgramData%\Epic\UnrealEngineLauncher\LauncherInstalled.dat (UE_4.26);
#   5. gewone mappen: Program Files, de eigen gebruikersmap, alle gebruikersmappen en de root van elke vaste schijf.
# Geldig = Engine\Binaries\Win64\UE4Editor-Cmd.exe bestaat (cook.ps1 gebruikt die en UnrealPak.exe uit dezelfde map).
# Alleen ASCII in dit bestand: het gaat ook zonder BOM mee in de cookset.

$script:UESearch = New-Object System.Collections.Generic.List[string]
$script:UEVersion = "4.26"
$script:UEConfigFile = Join-Path $env:LOCALAPPDATA "ModLab\helper\ue-root.txt"

function Test-UERoot([string]$Dir) {
    if (-not $Dir) { return $false }
    try { return [bool](Test-Path -LiteralPath (Join-Path $Dir.Trim().Trim('"') "Engine\Binaries\Win64\UE4Editor-Cmd.exe")) } catch { return $false }
}

function Add-UETry([string]$Where, [string]$Dir) {
    # $Dir leeg = op die plek stond niets; anders: geldig of niet
    if (-not $Dir) { $script:UESearch.Add("$Where -> (niets)"); return $false }
    $Dir = $Dir.Trim().Trim('"').TrimEnd('\')
    if (Test-UERoot $Dir) { $script:UESearch.Add("$Where -> $Dir (GEVONDEN)"); return $true }
    $script:UESearch.Add("$Where -> $Dir (geen Engine\Binaries\Win64\UE4Editor-Cmd.exe)")
    return $false
}

function Get-UERegistryDir([Microsoft.Win32.RegistryHive]$Hive, [Microsoft.Win32.RegistryView]$View) {
    $base = $null
    $key = $null
    try {
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($Hive, $View)
        $key = $base.OpenSubKey("SOFTWARE\EpicGames\Unreal Engine\$script:UEVersion")
        if ($key) { return [string]$key.GetValue("InstalledDirectory") }
    }
    catch {}
    finally {
        if ($key) { $key.Close() }
        if ($base) { $base.Close() }
    }
    return ""
}

function Find-UE {
    $script:UESearch.Clear()
    $ver = $script:UEVersion
    $app = "UE_$ver"

    # 1. UE4_ROOT
    foreach ($scope in @("Process", "User", "Machine")) {
        $d = ""
        try { $d = [Environment]::GetEnvironmentVariable("UE4_ROOT", $scope) } catch {}
        if (Add-UETry "UE4_ROOT ($scope)" $d) { return $d.Trim().Trim('"').TrimEnd('\') }
    }

    # 2. door install-helper bewaard pad
    $d = ""
    try { if (Test-Path -LiteralPath $script:UEConfigFile) { $d = (Get-Content -LiteralPath $script:UEConfigFile -TotalCount 1) } } catch {}
    if (Add-UETry "bewaard pad ($script:UEConfigFile)" $d) { return $d.Trim().Trim('"').TrimEnd('\') }

    # 3. register, 64- en 32-bit weergave (een 32-bit PowerShell ziet anders alleen WOW6432Node)
    foreach ($hive in @([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryHive]::CurrentUser)) {
        foreach ($view in @([Microsoft.Win32.RegistryView]::Registry64, [Microsoft.Win32.RegistryView]::Registry32)) {
            $d = Get-UERegistryDir $hive $view
            $short = if ($hive -eq [Microsoft.Win32.RegistryHive]::LocalMachine) { "HKLM" } else { "HKCU" }
            $bits = if ($view -eq [Microsoft.Win32.RegistryView]::Registry64) { "64-bit" } else { "32-bit" }
            if (Add-UETry "register $short\SOFTWARE\EpicGames\Unreal Engine\$ver ($bits)" $d) { return $d.Trim().Trim('"').TrimEnd('\') }
        }
    }

    # 4. lijst van de Epic Games Launcher
    $pd = if ($env:ProgramData) { $env:ProgramData } else { "C:\ProgramData" }
    $dat = Join-Path $pd "Epic\UnrealEngineLauncher\LauncherInstalled.dat"
    $found = $false
    try {
        if (Test-Path -LiteralPath $dat) {
            $j = Get-Content -LiteralPath $dat -Raw | ConvertFrom-Json
            foreach ($it in @($j.InstallationList)) {
                if ($it -and $it.AppName -eq $app) {
                    $found = $true
                    if (Add-UETry "Epic Games Launcher ($dat)" ([string]$it.InstallLocation)) { return ([string]$it.InstallLocation).Trim().TrimEnd('\') }
                }
            }
            if (-not $found) { $script:UESearch.Add("Epic Games Launcher ($dat) -> geen $app in de lijst") }
        }
        else { $script:UESearch.Add("Epic Games Launcher ($dat) -> bestand bestaat niet") }
    }
    catch { $script:UESearch.Add("Epic Games Launcher ($dat) -> niet te lezen: $($_.Exception.Message)") }

    # 5. gewone mappen
    $dirs = New-Object System.Collections.Generic.List[string]
    foreach ($pf in @($env:ProgramFiles, $env:ProgramW6432, ${env:ProgramFiles(x86)})) { if ($pf) { $dirs.Add((Join-Path $pf "Epic Games\$app")) } }
    if ($env:USERPROFILE) { $dirs.Add((Join-Path $env:USERPROFILE "Epic Games\$app")) }
    try {
        $users = Join-Path $env:SystemDrive "Users"
        foreach ($u in (Get-ChildItem -LiteralPath $users -Directory -ErrorAction SilentlyContinue)) { $dirs.Add((Join-Path $u.FullName "Epic Games\$app")) }
    }
    catch {}
    try {
        foreach ($drv in [System.IO.DriveInfo]::GetDrives()) {
            if ($drv.DriveType -ne [System.IO.DriveType]::Fixed -or -not $drv.IsReady) { continue }
            $dirs.Add((Join-Path $drv.RootDirectory.FullName "Epic Games\$app"))
            $dirs.Add((Join-Path $drv.RootDirectory.FullName "Program Files\Epic Games\$app"))
        }
    }
    catch {}
    $seen = @{}
    foreach ($d in $dirs) {
        $k = $d.ToLowerInvariant()
        if ($seen.ContainsKey($k)) { continue }
        $seen[$k] = $true
        if (Test-Path -LiteralPath $d) {
            if (Add-UETry "map" $d) { return $d }
        }
        else { $script:UESearch.Add("map $d -> bestaat niet") }
    }
    return ""
}

function Save-UERoot([string]$Dir) {
    # het gevonden pad bewaren voor het hulpje en cook.ps1 (stap 2 van Find-UE)
    try {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $script:UEConfigFile) | Out-Null
        [System.IO.File]::WriteAllText($script:UEConfigFile, $Dir, (New-Object System.Text.UTF8Encoding($false)))
    }
    catch {}
}

function Write-UESearch([string]$Prefix = "  ") {
    foreach ($l in $script:UESearch) { Write-Host "$Prefix$l" }
}
