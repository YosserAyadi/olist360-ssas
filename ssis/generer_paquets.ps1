# Génère les paquets SSIS (.dtsx) avec le modèle objet SSIS 2025 (Microsoft.SqlServer.ManagedDTS 17).
# Les paquets s'ouvrent ensuite dans Visual Studio (extension « SQL Server Integration Services Projects »)
# et s'exécutent avec DTExec. Chaque étape ETL est une tâche « Exécuter SQL » appelant une procédure etl.p_*,
# enchaînée par des contraintes de précédence (dimensions puis faits) ; un gestionnaire OnError journalise l'échec.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName 'Microsoft.SqlServer.ManagedDTS, Version=17.0.0.0, Culture=neutral, PublicKeyToken=89845dcd8080cc91'
$racine = Split-Path $PSScriptRoot -Parent
$app = New-Object Microsoft.SqlServer.Dts.Runtime.Application
$CNX = 'Data Source=localhost\SQL2025;Initial Catalog=Olist360DW;Provider=MSOLEDBSQL19.1;Integrated Security=SSPI;Use Encryption for Data=Optional;Trust Server Certificate=True;Application Name=SSIS-Olist360;'

function New-Paquet([string]$nom, [string]$description) {
    $p = New-Object Microsoft.SqlServer.Dts.Runtime.Package
    $p.Name = $nom; $p.Description = $description
    $p.ProtectionLevel = 'DontSaveSensitive'
    $cm = $p.Connections.Add('OLEDB'); $cm.Name = 'Olist360DW'; $cm.ConnectionString = $CNX
    return $p
}
function Add-Sql($conteneur, $paquet, [string]$nom, [string]$expression, [string]$description = '') {
    $t = $conteneur.Executables.Add('STOCK:SQLTask')
    $t.Name = $nom; $t.Description = $description
    $t.Properties['Connection'].SetValue($t, $paquet.Connections['Olist360DW'].ID)
    $t.Properties['SqlStatementSource'].SetValue($t, 'SELECT 1')
    $t.Properties['TimeOut'].SetValue($t, [uint32]0)
    [void]$t.SetExpression('SqlStatementSource', $expression)
    return $t
}
function Add-TraitementCube($conteneur, $paquet, [string]$nom, [string]$mode) {
    # tâche « Exécuter SQL » sur la connexion OLE DB MSOLAP : envoie une commande XMLA de traitement à SSAS
    if (-not $paquet.Connections.Contains('Olist360_SSAS')) {
        $c = $paquet.Connections.Add('OLEDB'); $c.Name = 'Olist360_SSAS'
        $c.ConnectionString = 'Provider=MSOLAP;Data Source=localhost\SQL2025MD;Initial Catalog=Olist360;'
    }
    $ns = 'http://schemas.microsoft.com/analysisservices/2003/engine'
    if ($mode -eq 'Complet') {
        $xmla = "<Batch xmlns=`"$ns`"><Process><Object><DatabaseID>Olist360</DatabaseID></Object><Type>ProcessFull</Type></Process></Batch>"
    } else {
        $ops = foreach ($d in 'Temps', 'Produit', 'Vendeur', 'Géographie', 'Client', 'Paiement', 'Profil Livraison') {
            "<Process><Object><DatabaseID>Olist360</DatabaseID><DimensionID>$d</DimensionID></Object><Type>ProcessUpdate</Type></Process>" }
        $ops += foreach ($mg in 'Ventes', 'Livraison', 'Paiement') {
            "<Process><Object><DatabaseID>Olist360</DatabaseID><CubeID>Olist360</CubeID><MeasureGroupID>$mg</MeasureGroupID><PartitionID>$($mg)_courante</PartitionID></Object><Type>ProcessFull</Type></Process>" }
        $xmla = "<Batch xmlns=`"$ns`" Transaction=`"true`">" + ($ops -join '') + '</Batch>'
    }
    $t = $conteneur.Executables.Add('STOCK:SQLTask')
    $t.Name = $nom
    $t.Description = "Traitement MOLAP ($mode) déclenché à la fin du lot ETL"
    $t.Properties['Connection'].SetValue($t, $paquet.Connections['Olist360_SSAS'].ID)
    $t.Properties['SqlStatementSource'].SetValue($t, $xmla)
    $t.Properties['TimeOut'].SetValue($t, [uint32]0)
    return $t
}
function Join-Taches($conteneur, [object[]]$taches) {
    for ($i = 1; $i -lt $taches.Count; $i++) {
        $pc = $conteneur.PrecedenceConstraints.Add($taches[$i - 1], $taches[$i]); $pc.Value = 'Success'
    }
}
function Add-GestionErreur($p) {
    $eh = $p.EventHandlers.Add('OnError')
    $t = $eh.Executables.Add('STOCK:SQLTask'); $t.Name = 'Journaliser l''échec du lot'
    $t.Properties['Connection'].SetValue($t, $p.Connections['Olist360DW'].ID)
    $t.Properties['SqlStatementSource'].SetValue($t, 'SELECT 1')
    [void]$t.SetExpression('SqlStatementSource', '"EXEC etl.p_echec_lot ''" + @[User::batch_id] + "'', N''" + REPLACE(LEFT(@[System::ErrorDescription], 3500), "''", "''''") + "''"')
}
function Exec([string]$proc, [string]$suite = '') { return '"EXEC etl.' + $proc + ' ''" + @[User::batch_id] + "''' + $suite + '"' }
$PS = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'

# ======================= Chargement_initial.dtsx (S1 : export Databricks) =======================
$p = New-Paquet 'Chargement_initial' 'Chargement initial de l''historique Olist (export Gold Databricks) : staging → validation R1-R7 → dimensions → faits'
[void]$p.Variables.Add('batch_id', $false, 'User', 'S1-INITIAL')
[void]$p.Variables.Add('dossier_export', $false, 'User', "$racine\data\export")
$debut = Add-Sql $p $p 'Début du lot' ('"EXEC etl.p_debut_lot ''" + @[User::batch_id] + "'', ''S1_OLIST'', N''" + @[User::dossier_export] + "''"')
$seq = $p.Executables.Add('STOCK:SEQUENCE'); $seq.Name = 'Extraction S1 - BULK INSERT des CSV Gold'
$vider = Add-Sql $seq $p 'Vider la zone d''atterrissage' '"TRUNCATE TABLE stg.import_lignes; TRUNCATE TABLE stg.import_paiements; TRUNCATE TABLE stg.import_avis; TRUNCATE TABLE stg.import_geo;"'
foreach ($f in @(@('lignes', 'import_lignes'), @('paiements', 'import_paiements'), @('avis', 'import_avis'), @('geo', 'import_geo'))) {
    $b = Add-Sql $seq $p "Charger le fichier $($f[0])" ('"BULK INSERT stg.' + $f[1] + ' FROM ''" + @[User::dossier_export] + "\\' + $f[0] + '.csv'' WITH (FORMAT = ''CSV'', FIRSTROW = 2, CODEPAGE = ''65001'', FIELDQUOTE = ''\"'', ROWTERMINATOR = ''0x0a'', TABLOCK)"')
    $pc = $seq.PrecedenceConstraints.Add($vider, $b); $pc.Value = 'Success'
}
$imp = Add-Sql $p $p 'Copier dans le staging du lot' (Exec 'p_importer_s1')
$val = Add-Sql $p $p 'Valider (règles R1 à R7, rejets)' (Exec 'p_valider')
$dim = Add-Sql $p $p 'Charger les dimensions (SCD1, SCD2 Client)' (Exec 'p_charger_dimensions')
$fai = Add-Sql $p $p 'Charger les faits (MERGE, membre -1)' (Exec 'p_charger_faits')
$fin = Add-Sql $p $p 'Fin du lot (contrôle de bouclage)' (Exec 'p_fin_lot')
Join-Taches $p @($debut, $seq, $imp, $val, $dim, $fai, $fin)
Add-GestionErreur $p
$app.SaveToXml("$PSScriptRoot\Chargement_initial.dtsx", $p, $null)

# ======================= Incremental (S2 : lot déposé par le listener), en deux paquets =======================
# Le listener enchaîne : Incremental_validation.dtsx (R1-R7) → scripts\gardien_ia.py scorer (R8, quarantaine IA)
#                        → Incremental.dtsx (dimensions, faits, contrôle de bouclage, cube)
$p = New-Paquet 'Incremental_validation' 'Lot incrémental S2 (déjà copié dans stg.*_brut par le listener) : début du lot et validation R1-R7'
[void]$p.Variables.Add('batch_id', $false, 'User', 'S2-TEST')
[void]$p.Variables.Add('fichier', $false, 'User', '')
$debut = Add-Sql $p $p 'Début du lot' ('"EXEC etl.p_debut_lot ''" + @[User::batch_id] + "'', ''S2_SIMULE'', N''" + @[User::fichier] + "''"')
$val = Add-Sql $p $p 'Valider (règles R1 à R7, rejets)' (Exec 'p_valider')
Join-Taches $p @($debut, $val)
Add-GestionErreur $p
$app.SaveToXml("$PSScriptRoot\Incremental_validation.dtsx", $p, $null)

$p = New-Paquet 'Incremental' 'Lot incrémental S2 après la validation R1-R7 et le gardien IA R8 : dimensions, faits, contrôle de bouclage, cube'
[void]$p.Variables.Add('batch_id', $false, 'User', 'S2-TEST')
$dim = Add-Sql $p $p 'Charger les dimensions (SCD1, SCD2 Client)' (Exec 'p_charger_dimensions')
$fai = Add-Sql $p $p 'Charger les faits (MERGE, membre -1)' (Exec 'p_charger_faits')
$fin = Add-Sql $p $p 'Fin du lot (contrôle de bouclage, quarantaine R8 comprise)' (Exec 'p_fin_lot')
$cub = Add-TraitementCube $p $p 'Traiter le cube - partitions courantes' 'Incremental'
Join-Taches $p @($dim, $fai, $fin, $cub)
Add-GestionErreur $p
$app.SaveToXml("$PSScriptRoot\Incremental.dtsx", $p, $null)

# ======================= Referentiels.dtsx (S3, S4 : après les appels d'API) =======================
$p = New-Paquet 'Referentiels' 'Recalcul des montants EUR (S3) et des précipitations / profils de livraison (S4) après rafraîchissement des API'
[void]$p.Variables.Add('batch_id', $false, 'User', 'REF')
$act = Add-Sql $p $p 'Actualiser EUR et météo dans les faits' '"EXEC etl.p_actualiser_referentiels"'
$cub = Add-TraitementCube $p $p 'Traiter le cube - partitions courantes' 'Incremental'
Join-Taches $p @($act, $cub)
$app.SaveToXml("$PSScriptRoot\Referentiels.dtsx", $p, $null)

# ======================= Master.dtsx (orchestration du chargement initial) =======================
$p = New-Paquet 'Master' 'Orchestration : chargement initial complet puis traitement complet du cube MOLAP'
[void]$p.Variables.Add('batch_id', $false, 'User', 'S1-INITIAL')
$fc = $p.Connections.Add('FILE'); $fc.Name = 'Paquet Chargement_initial'; $fc.ConnectionString = "$PSScriptRoot\Chargement_initial.dtsx"
$ep = $p.Executables.Add('Microsoft.ExecutePackageTask'); $ep.Name = 'Exécuter Chargement_initial'
$ep.Properties['UseProjectReference'].SetValue($ep, $false)
$ep.Properties['Connection'].SetValue($ep, $fc.ID)
$cub = Add-TraitementCube $p $p 'Traiter le cube - complet' 'Complet'
Join-Taches $p @($ep, $cub)
$app.SaveToXml("$PSScriptRoot\Master.dtsx", $p, $null)

Get-ChildItem $PSScriptRoot -Filter *.dtsx | ForEach-Object { "{0,-24} {1,8:N0} octets" -f $_.Name, $_.Length }
