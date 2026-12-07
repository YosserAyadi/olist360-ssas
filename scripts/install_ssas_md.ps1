# Ajoute une instance Analysis Services en mode MULTIDIMENSIONNEL (MOLAP) : SQL2025MD.
# L'instance SQL2025 existante a ete installee en mode TABULAR, qui ne fournit pas de cube MOLAP.
# A lancer en administrateur (UAC). Aucun mot de passe n'est demande : authentification Windows.
$ErrorActionPreference = 'Stop'
$dir    = 'C:\SQL2025_Setup'
$status = 'C:\dev\olist360-ssas\docs\install_ssas_md.log'
function Write-Status($m) { "$(Get-Date -Format 'HH:mm:ss') $m" | Add-Content $status; Write-Host $m -ForegroundColor Cyan }
Set-Content $status ''
try {
    $iso = Get-ChildItem $dir -Filter *.iso | Select-Object -First 1
    $img = Mount-DiskImage -ImagePath $iso.FullName -PassThru
    $drv = ($img | Get-Volume).DriveLetter
    Write-Status "ISO montee sur ${drv}:"
    $me = "$env:USERDOMAIN\$env:USERNAME"
    $setupArgs = @('/QS', '/ACTION=Install', '/IACCEPTSQLSERVERLICENSETERMS', '/FEATURES=AS',
                   '/INSTANCENAME=SQL2025MD', '/INSTANCEID=SQL2025MD', '/ASSERVERMODE=MULTIDIMENSIONAL',
                   "/ASSYSADMINACCOUNTS=`"$me`"", '/ASSVCSTARTUPTYPE=Automatic', '/UPDATEENABLED=False')
    Write-Status "Installation SSAS Multidimensionnel (instance SQL2025MD, admin $me)..."
    $p = Start-Process "${drv}:\setup.exe" -ArgumentList $setupArgs -Wait -PassThru
    Write-Status "setup.exe termine, code $($p.ExitCode)"
    Dismount-DiskImage -ImagePath $iso.FullName | Out-Null
    if ($p.ExitCode -eq 0 -or $p.ExitCode -eq 3010) { Write-Status 'RESULT=OK' } else { Write-Status "RESULT=FAIL $($p.ExitCode)" }
}
catch { Write-Status "RESULT=ERROR $($_.Exception.Message)" }
Start-Sleep 10
