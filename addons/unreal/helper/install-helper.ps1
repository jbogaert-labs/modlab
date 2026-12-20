# ModLab-hulpje installeren (eenmalig, zonder beheerdersrechten). Gestart door install-helper.bat.
#   - kopieert het hulpje en het projectsjabloon naar %LOCALAPPDATA%\ModLab\helper (buiten de gedeelde map, zodat
#     niets op de gedeelde map later het hulpje kan veranderen);
#   - maakt een snelkoppeling in de map Opstarten, zodat het hulpje bij het aanmelden verborgen start;
#   - start het hulpje meteen;
#   - zoekt Unreal Engine 4.26 (find-ue.ps1, dezelfde functie als het hulpje) en bewaart het pad, of legt uit hoe
#     UE4_ROOT te zetten als hij niet gevonden is.
# De map met de drie games is drie mappen boven deze map: <games>\<game>\ModLab-cook\_helper.
$ErrorActionPreference = "Stop"
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = (Resolve-Path (Join-Path $Src "..\..\..")).Path
$Dst = Join-Path $env:LOCALAPPDATA "ModLab\helper"

Write-Host "ModLab-hulpje installeren"
Write-Host "  games:   $Root"
Write-Host "  hulpje:  $Dst"
New-Item -ItemType Directory -Force -Path $Dst | Out-Null
Copy-Item -LiteralPath (Join-Path $Src "modlab-helper.ps1") -Destination $Dst -Force
if (Test-Path (Join-Path $Dst "template")) { Remove-Item -LiteralPath (Join-Path $Dst "template") -Recurse -Force }
Copy-Item -LiteralPath (Join-Path $Src "template") -Destination $Dst -Recurse -Force

# Unreal Engine 4.26 zoeken met dezelfde functie als het hulpje en cook.ps1; het gevonden pad bewaren (voor het
# hulpje start, zodat dat het meteen gebruikt)
. (Join-Path $Dst "template\find-ue.ps1")
$UE = Find-UE
Write-Host ""
if ($UE) {
    Save-UERoot $UE
    Write-Host "Unreal Engine 4.26 gevonden: $UE" -ForegroundColor Green
    Write-Host "(pad bewaard in $script:UEConfigFile)"
}
else {
    Write-Host "Let op: Unreal Engine 4.26 is niet gevonden. Hier is gezocht:" -ForegroundColor Yellow
    Write-UESearch "    "
    Write-Host ""
    Write-Host "Nog niet geinstalleerd? Epic Games Launcher > Unreal Engine > Bibliotheek > + > 4.26." -ForegroundColor Yellow
    Write-Host "Staat hij in een andere map? Zet UE4_ROOT op die map (de map met Engine\Binaries\Win64\UE4Editor-Cmd.exe)," -ForegroundColor Yellow
    Write-Host "bv. in PowerShell:" -ForegroundColor Yellow
    Write-Host "    [Environment]::SetEnvironmentVariable('UE4_ROOT', 'D:\Pad\naar\UE_4.26', 'User')"
    Write-Host "en dubbelklik daarna install-helper.bat opnieuw. Het hulpje zoekt ook zelf elke halve minuut opnieuw." -ForegroundColor Yellow
}
Write-Host ""

# oud hulpje stoppen (een nieuwe versie neemt het over)
Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*modlab-helper.ps1*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

$HelperArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Dst\modlab-helper.ps1`" -Root `"$Root`""
$Startup = [Environment]::GetFolderPath("Startup")
$Lnk = Join-Path $Startup "ModLab-hulpje.lnk"
$Shell = New-Object -ComObject WScript.Shell
$S = $Shell.CreateShortcut($Lnk)
$S.TargetPath = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
$S.Arguments = $HelperArgs
$S.WindowStyle = 7
$S.Description = "ModLab-hulpje: cookt auto's voor de GTA V-automod"
$S.Save()

Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -ArgumentList $HelperArgs -WindowStyle Hidden
Write-Host ""
Write-Host "Klaar. Het hulpje draait nu op de achtergrond en start voortaan vanzelf bij het aanmelden."
Write-Host "In ModLab (GTA V-automod) zie je binnen enkele seconden 'hulpje actief'."
