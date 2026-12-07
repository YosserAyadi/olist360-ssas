# Traitement du cube MOLAP Olist360, appelé par SSIS à la fin de chaque lot ETL.
#  -Mode Complet     : ProcessFull de toute la base (chargement initial)
#  -Mode Incremental : ProcessUpdate des dimensions (nouveaux produits, clients, vendeurs…)
#                      puis ProcessFull des seules partitions « courante » (données simulées S2) ;
#                      les partitions « historique » (2016-2018) ne sont pas retraitées.
param([ValidateSet('Complet', 'Incremental')][string]$Mode = 'Incremental', [string]$Serveur = 'localhost\SQL2025MD')
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\amo.ps1"
$t0 = Get-Date
$srv = New-Object Microsoft.AnalysisServices.Server
$srv.Connect($Serveur)
$db = $srv.Databases.FindByName('Olist360')
if (-not $db) { throw 'Base SSAS Olist360 absente : lancer ssas\construire_cube.ps1' }
if ($Mode -eq 'Complet') {
    $db.Process([Microsoft.AnalysisServices.ProcessType]::ProcessFull)
} else {
    $srv.CaptureXml = $true
    foreach ($d in $db.Dimensions) { $d.Process([Microsoft.AnalysisServices.ProcessType]::ProcessUpdate) }
    foreach ($mg in $db.Cubes['Olist360'].MeasureGroups) {
        foreach ($p in $mg.Partitions) { if ($p.Name -like '*_courante') { $p.Process([Microsoft.AnalysisServices.ProcessType]::ProcessFull) } }
    }
    $srv.CaptureXml = $false
    $res = $srv.ExecuteCaptureLog($true, $false)          # une seule transaction
    foreach ($r in $res) { foreach ($m in $r.Messages) { if ($m -is [Microsoft.AnalysisServices.XmlaError]) { throw $m.Description } } }
}
$srv.Disconnect()
Write-Host ("Cube Olist360 traité (mode {0}) en {1:N1} s" -f $Mode, ((Get-Date) - $t0).TotalSeconds)
