# Construit, déploie et traite la base SSAS Multidimensionnelle « Olist360 » (MOLAP) avec AMO.
# Équivalent scripté d'un projet « Analysis Services Multidimensional » de Visual Studio :
# source de données → vue de source de données → 7 dimensions (hiérarchies, relations d'attributs)
# → cube (3 groupes de mesures, partitions historique/courante, conception d'agrégations, mesures calculées).
# Usage : powershell -File ssas\construire_cube.ps1 [-Traiter]   (écrit aussi ssas\Olist360.xmla)
param([string]$Serveur = 'localhost\SQL2025MD', [string]$Sql = 'localhost\SQL2025', [switch]$Traiter)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\amo.ps1"

$srv = New-Object Microsoft.AnalysisServices.Server
$srv.Connect($Serveur)
$ancienne = $srv.Databases.FindByName('Olist360')
if ($ancienne) { $ancienne.Drop() }
$db = $srv.Databases.Add('Olist360')
$db.Language = 1036
$db.Collation = 'Latin1_General_CI_AS'

# ---------- source de données ----------
$ds = New-Object Microsoft.AnalysisServices.RelationalDataSource('Olist360DW', 'Olist360DW')
$ds.ConnectionString = "Provider=MSOLEDBSQL19.1;Data Source=$Sql;Integrated Security=SSPI;Initial Catalog=Olist360DW;Use Encryption for Data=Optional;Trust Server Certificate=True"
$ds.ImpersonationInfo = New-Object Microsoft.AnalysisServices.ImpersonationInfo([Microsoft.AnalysisServices.ImpersonationMode]::ImpersonateServiceAccount)
[void]$db.DataSources.Add($ds)

# ---------- vue de source de données (schéma des vues cube.*) ----------
$dset = New-Object System.Data.DataSet('Olist360DSV')
$cn = New-Object System.Data.SqlClient.SqlConnection("Server=$Sql;Database=Olist360DW;Integrated Security=true")
foreach ($v in 'v_Temps', 'v_Produit', 'v_Vendeur', 'v_Geographie', 'v_Client', 'v_Paiement', 'v_Profil_Livraison',
                'v_F_Ventes', 'v_F_Livraison', 'v_F_Paiement') {
    $t = New-Object System.Data.DataTable("cube_$v")
    $da = New-Object System.Data.SqlClient.SqlDataAdapter("SELECT * FROM cube.$v", $cn)
    [void]$da.FillSchema($t, [System.Data.SchemaType]::Mapped)
    $t.ExtendedProperties['TableType'] = 'View'
    $t.ExtendedProperties['DbSchemaName'] = 'cube'
    $t.ExtendedProperties['DbTableName'] = $v
    $t.ExtendedProperties['FriendlyName'] = $v
    $dset.Tables.Add($t)
}
function Add-Relation($fait, $dim, $col) {
    [void]$dset.Relations.Add("FK_$($fait)_$($dim)_$col", $dset.Tables["cube_$dim"].Columns[$col], $dset.Tables["cube_$fait"].Columns[$col], $false)
}
'v_Temps:date_sk', 'v_Produit:produit_sk', 'v_Vendeur:vendeur_sk', 'v_Geographie:geo_sk', 'v_Client:client_sk' |
    ForEach-Object { $d, $c = $_ -split ':'; Add-Relation 'v_F_Ventes' $d $c }
'v_Temps:date_sk', 'v_Vendeur:vendeur_sk', 'v_Geographie:geo_sk', 'v_Client:client_sk', 'v_Profil_Livraison:profil_sk' |
    ForEach-Object { $d, $c = $_ -split ':'; Add-Relation 'v_F_Livraison' $d $c }
'v_Temps:date_sk', 'v_Paiement:paiement_sk' | ForEach-Object { $d, $c = $_ -split ':'; Add-Relation 'v_F_Paiement' $d $c }
$dsv = New-Object Microsoft.AnalysisServices.DataSourceView('Olist360DSV', 'Olist360DSV')
$dsv.DataSourceID = 'Olist360DW'
$dsv.Schema = $dset
[void]$db.DataSourceViews.Add($dsv)

function New-Col([string]$table, [string]$col) {
    $dc = $dset.Tables["cube_$table"].Columns[$col]
    if (-not $dc) { throw "Colonne inconnue cube.$table.$col" }
    $type = [Microsoft.AnalysisServices.OleDbTypeConverter]::GetRestrictedOleDbType($dc.DataType)
    $di = New-Object Microsoft.AnalysisServices.DataItem("cube_$table", $col, $type)
    if ($dc.DataType -eq [string]) { $di.DataSize = [Math]::Max($dc.MaxLength, 1) }
    return $di
}

# ---------- dimensions ----------
function New-Dim([string]$nom) {
    $d = $db.Dimensions.Add($nom)
    $d.Source = New-Object Microsoft.AnalysisServices.DataSourceViewBinding('Olist360DSV')
    $d.StorageMode = 'Molap'
    return $d
}
function Add-Attr($dim, [string]$nom, [string]$table, [string]$colCle, [string]$libelle, [switch]$Cle, [string]$Tri = 'Name') {
    $a = $dim.Attributes.Add($nom)
    if ($Cle) { $a.Usage = 'Key' }
    [void]$a.KeyColumns.Add((New-Col $table $colCle))
    if ($libelle) { $a.NameColumn = New-Col $table $libelle }
    $a.OrderBy = $Tri
    return $a
}
function Add-Hier($dim, [string]$nom, [string[]]$niveaux) {
    $h = $dim.Hierarchies.Add($nom)
    foreach ($n in $niveaux) { $l = $h.Levels.Add($n); $l.SourceAttributeID = $n }
}

# Temps : Jour → Mois → Trimestre → Année
$d = New-Dim 'Temps'; $d.Type = 'Time'
$a = Add-Attr $d 'Jour' 'v_Temps' 'date_sk' 'lib_jour' -Cle -Tri Key; [void]$a.AttributeRelationships.Add('Mois')
$a = Add-Attr $d 'Mois' 'v_Temps' 'cle_mois' 'lib_mois' -Tri Key; [void]$a.AttributeRelationships.Add('Trimestre')
$a = Add-Attr $d 'Trimestre' 'v_Temps' 'cle_trimestre' 'lib_trimestre' -Tri Key; [void]$a.AttributeRelationships.Add('Année')
[void](Add-Attr $d 'Année' 'v_Temps' 'annee' 'lib_annee' -Tri Key)
Add-Hier $d 'Calendrier' @('Année', 'Trimestre', 'Mois', 'Jour')

# Produit : Produit → Catégorie
$d = New-Dim 'Produit'
$a = Add-Attr $d 'Produit' 'v_Produit' 'produit_sk' 'product_id' -Cle
[void]$a.AttributeRelationships.Add('Catégorie'); [void]$a.AttributeRelationships.Add('Catégorie EN')
[void](Add-Attr $d 'Catégorie' 'v_Produit' 'categorie' $null)
[void](Add-Attr $d 'Catégorie EN' 'v_Produit' 'categorie_en' $null)
Add-Hier $d 'Catégories' @('Catégorie', 'Produit')

# Vendeur
$d = New-Dim 'Vendeur'
$a = Add-Attr $d 'Vendeur' 'v_Vendeur' 'vendeur_sk' 'seller_id' -Cle
[void]$a.AttributeRelationships.Add('Ville vendeur'); [void]$a.AttributeRelationships.Add('État vendeur')
[void](Add-Attr $d 'Ville vendeur' 'v_Vendeur' 'ville' $null)
[void](Add-Attr $d 'État vendeur' 'v_Vendeur' 'etat' $null)

# Géographie (localisation du client) : Ville → État → Région
$d = New-Dim 'Géographie'
$a = Add-Attr $d 'Ville' 'v_Geographie' 'geo_sk' 'lib_ville' -Cle; [void]$a.AttributeRelationships.Add('État')
$a = Add-Attr $d 'État' 'v_Geographie' 'etat' 'nom_etat'; [void]$a.AttributeRelationships.Add('Région')
[void](Add-Attr $d 'Région' 'v_Geographie' 'region' $null)
Add-Hier $d 'Région - État - Ville' @('Région', 'État', 'Ville')

# Client (SCD2 : une version par localisation)
$d = New-Dim 'Client'
$a = Add-Attr $d 'Client' 'v_Client' 'client_sk' 'customer_unique_id' -Cle
[void]$a.AttributeRelationships.Add('Ville client'); [void]$a.AttributeRelationships.Add('État client'); [void]$a.AttributeRelationships.Add('Version')
[void](Add-Attr $d 'Ville client' 'v_Client' 'ville' $null)
[void](Add-Attr $d 'État client' 'v_Client' 'etat' $null)
[void](Add-Attr $d 'Version' 'v_Client' 'version' $null)

# Paiement
$d = New-Dim 'Paiement'
$a = Add-Attr $d 'Type de paiement' 'v_Paiement' 'paiement_sk' 'lib_paiement' -Cle

# Profil de livraison (dimension junk : tranche de retard × tranche de pluie)
$d = New-Dim 'Profil Livraison'
$a = Add-Attr $d 'Profil' 'v_Profil_Livraison' 'profil_sk' $null -Cle
[void]$a.AttributeRelationships.Add('Tranche de retard'); [void]$a.AttributeRelationships.Add('Tranche de pluie')
$a.AttributeHierarchyVisible = $false
[void](Add-Attr $d 'Tranche de retard' 'v_Profil_Livraison' 'ordre_retard' 'tranche_retard' -Tri Key)
[void](Add-Attr $d 'Tranche de pluie' 'v_Profil_Livraison' 'ordre_pluie' 'tranche_pluie' -Tri Key)

# ---------- cube ----------
$cube = $db.Cubes.Add('Olist360')
$cube.Source = New-Object Microsoft.AnalysisServices.DataSourceViewBinding('Olist360DSV')
$cube.StorageMode = 'Molap'
$cube.Language = 1036
foreach ($dim in $db.Dimensions) { [void]$cube.Dimensions.Add($dim.ID) }

function Add-Mesure($mg, [string]$nom, [string]$table, [string]$col, [string]$format = '#,##0.00') {
    $m = $mg.Measures.Add($nom)
    $m.AggregateFunction = 'Sum'
    $m.FormatString = $format
    $m.Source = New-Col $table $col
    $m.Source.NullProcessing = 'ZeroOrBlank'
    # type de stockage explicite : sinon la mesure hérite du type source (tinyint → débordement des sommes)
    if ($format -eq '#,##0') { $m.Source.DataType = 'BigInt'; $m.DataType = 'BigInt' }
    return $m
}
function Add-LienDim($mg, [string]$dim, [string]$attrCle, [string]$table, [string]$col) {
    $r = New-Object Microsoft.AnalysisServices.RegularMeasureGroupDimension($dim)
    [void]$mg.Dimensions.Add($r)
    $ga = $r.Attributes.Add($attrCle)
    $ga.Type = 'Granularity'
    [void]$ga.KeyColumns.Add((New-Col $table $col))
}
function Add-Partitions($mg, [string]$vue) {
    foreach ($p in @(@('historique', 'date_sk < 20190101'), @('courante', 'date_sk >= 20190101'))) {
        $part = $mg.Partitions.Add("$($mg.Name)_$($p[0])")
        $part.Source = New-Object Microsoft.AnalysisServices.QueryBinding('Olist360DW', "SELECT * FROM cube.$vue WHERE $($p[1])")
        $part.StorageMode = 'Molap'
    }
}
function Add-Agregations($mg, [object[]]$liste) {
    $ad = $mg.AggregationDesigns.Add("Agregations_$($mg.Name)")
    foreach ($ag in $liste) {
        $a = $ad.Aggregations.Add($ag.nom)
        foreach ($k in $ag.attributs.Keys) {
            $x = $a.Dimensions.Add($k)
            foreach ($attr in $ag.attributs[$k]) { [void]$x.Attributes.Add($attr) }
        }
    }
    foreach ($p in $mg.Partitions) { $p.AggregationDesignID = $ad.ID }
}

# Ventes (grain : article de commande)
$mg = $cube.MeasureGroups.Add('Ventes')
[void](Add-Mesure $mg 'CA' 'v_F_Ventes' 'ca')
[void](Add-Mesure $mg 'Frais de port' 'v_F_Ventes' 'frais_port')
[void](Add-Mesure $mg 'CA EUR' 'v_F_Ventes' 'ca_eur')
[void](Add-Mesure $mg 'Nb articles' 'v_F_Ventes' 'nb_articles' '#,##0')
Add-LienDim $mg 'Temps' 'Jour' 'v_F_Ventes' 'date_sk'
Add-LienDim $mg 'Produit' 'Produit' 'v_F_Ventes' 'produit_sk'
Add-LienDim $mg 'Vendeur' 'Vendeur' 'v_F_Ventes' 'vendeur_sk'
Add-LienDim $mg 'Géographie' 'Ville' 'v_F_Ventes' 'geo_sk'
Add-LienDim $mg 'Client' 'Client' 'v_F_Ventes' 'client_sk'
Add-Partitions $mg 'v_F_Ventes'
Add-Agregations $mg @(
    @{ nom = 'Mois x Categorie x Etat - cube A'; attributs = @{ 'Temps' = @('Mois'); 'Produit' = @('Catégorie'); 'Géographie' = @('État') } },
    @{ nom = 'Mois x Categorie'; attributs = @{ 'Temps' = @('Mois'); 'Produit' = @('Catégorie') } },
    @{ nom = 'Mois x Vendeur'; attributs = @{ 'Temps' = @('Mois'); 'Vendeur' = @('Vendeur') } })

# Livraison (grain : commande livrée × vendeur)
$mg = $cube.MeasureGroups.Add('Livraison')
[void](Add-Mesure $mg 'Jours de retard' 'v_F_Livraison' 'jours_retard' '#,##0')
[void](Add-Mesure $mg 'Délai total' 'v_F_Livraison' 'delai_total' '#,##0')
[void](Add-Mesure $mg 'Livraisons en retard' 'v_F_Livraison' 'ind_retard' '#,##0')
[void](Add-Mesure $mg 'Somme des notes' 'v_F_Livraison' 'note' '#,##0')
[void](Add-Mesure $mg 'Nb avis' 'v_F_Livraison' 'nb_avis' '#,##0')
[void](Add-Mesure $mg 'Précipitations mm' 'v_F_Livraison' 'precipitation_mm' '#,##0.0')
[void](Add-Mesure $mg 'Nb livraisons' 'v_F_Livraison' 'nb_livraisons' '#,##0')
Add-LienDim $mg 'Temps' 'Jour' 'v_F_Livraison' 'date_sk'
Add-LienDim $mg 'Vendeur' 'Vendeur' 'v_F_Livraison' 'vendeur_sk'
Add-LienDim $mg 'Géographie' 'Ville' 'v_F_Livraison' 'geo_sk'
Add-LienDim $mg 'Client' 'Client' 'v_F_Livraison' 'client_sk'
Add-LienDim $mg 'Profil Livraison' 'Profil' 'v_F_Livraison' 'profil_sk'
Add-Partitions $mg 'v_F_Livraison'
Add-Agregations $mg @(
    @{ nom = 'Mois x Etat'; attributs = @{ 'Temps' = @('Mois'); 'Géographie' = @('État') } },
    @{ nom = 'Tranches retard x pluie'; attributs = @{ 'Profil Livraison' = @('Tranche de retard', 'Tranche de pluie') } })

# Paiement (grain : ligne de paiement)
$mg = $cube.MeasureGroups.Add('Paiement')
[void](Add-Mesure $mg 'Valeur payée' 'v_F_Paiement' 'valeur_payee')
[void](Add-Mesure $mg 'Valeur payée EUR' 'v_F_Paiement' 'valeur_payee_eur')
[void](Add-Mesure $mg 'Nb échéances' 'v_F_Paiement' 'nb_echeances' '#,##0')
[void](Add-Mesure $mg 'Nb paiements' 'v_F_Paiement' 'nb_paiements' '#,##0')
Add-LienDim $mg 'Temps' 'Jour' 'v_F_Paiement' 'date_sk'
Add-LienDim $mg 'Paiement' 'Type de paiement' 'v_F_Paiement' 'paiement_sk'
Add-Partitions $mg 'v_F_Paiement'
Add-Agregations $mg @(@{ nom = 'Mois x Type'; attributs = @{ 'Temps' = @('Mois'); 'Paiement' = @('Type de paiement') } })

# mesures calculées (script MDX du cube)
$script = $cube.MdxScripts.Add('MdxScript')
$mdx = @'
CALCULATE;
CREATE MEMBER CURRENTCUBE.[Measures].[Retard moyen (j)] AS IIF([Measures].[Nb livraisons] = 0, NULL, [Measures].[Jours de retard] / [Measures].[Nb livraisons]), FORMAT_STRING = '0.00', ASSOCIATED_MEASURE_GROUP = 'Livraison';
CREATE MEMBER CURRENTCUBE.[Measures].[Taux de retard] AS IIF([Measures].[Nb livraisons] = 0, NULL, [Measures].[Livraisons en retard] / [Measures].[Nb livraisons]), FORMAT_STRING = 'Percent', ASSOCIATED_MEASURE_GROUP = 'Livraison';
CREATE MEMBER CURRENTCUBE.[Measures].[Délai moyen (j)] AS IIF([Measures].[Nb livraisons] = 0, NULL, [Measures].[Délai total] / [Measures].[Nb livraisons]), FORMAT_STRING = '0.0', ASSOCIATED_MEASURE_GROUP = 'Livraison';
CREATE MEMBER CURRENTCUBE.[Measures].[Note moyenne] AS IIF([Measures].[Nb avis] = 0, NULL, [Measures].[Somme des notes] / [Measures].[Nb avis]), FORMAT_STRING = '0.00', ASSOCIATED_MEASURE_GROUP = 'Livraison';
CREATE MEMBER CURRENTCUBE.[Measures].[Pluie moyenne (mm)] AS IIF([Measures].[Nb livraisons] = 0, NULL, [Measures].[Précipitations mm] / [Measures].[Nb livraisons]), FORMAT_STRING = '0.0', ASSOCIATED_MEASURE_GROUP = 'Livraison';
CREATE MEMBER CURRENTCUBE.[Measures].[Échéances moyennes] AS IIF([Measures].[Nb paiements] = 0, NULL, [Measures].[Nb échéances] / [Measures].[Nb paiements]), FORMAT_STRING = '0.00', ASSOCIATED_MEASURE_GROUP = 'Paiement';
CREATE MEMBER CURRENTCUBE.[Measures].[Prix moyen article] AS IIF([Measures].[Nb articles] = 0, NULL, [Measures].[CA] / [Measures].[Nb articles]), FORMAT_STRING = '#,##0.00', ASSOCIATED_MEASURE_GROUP = 'Ventes';
'@
$cmd = New-Object Microsoft.AnalysisServices.Command($mdx)
[void]$script.Commands.Add($cmd)

$db.Update([Microsoft.AnalysisServices.UpdateOptions]::ExpandFull)
Write-Host "Base SSAS Olist360 déployée sur $Serveur"

# script XMLA de la base (versionné)
$sw = New-Object System.IO.StringWriter
$xw = New-Object System.Xml.XmlTextWriter($sw); $xw.Formatting = 'Indented'
$scr = New-Object Microsoft.AnalysisServices.Scripter
$scr.ScriptCreate([Microsoft.AnalysisServices.MajorObject[]]@($db), $xw, $true)
$xw.Flush()
[IO.File]::WriteAllText("$PSScriptRoot\Olist360.xmla", $sw.ToString(), [Text.Encoding]::UTF8)

if ($Traiter) {
    $t0 = Get-Date
    $db.Process([Microsoft.AnalysisServices.ProcessType]::ProcessFull)
    Write-Host ("Traitement complet terminé en {0:N1} s" -f ((Get-Date) - $t0).TotalSeconds)
}
$srv.Disconnect()
