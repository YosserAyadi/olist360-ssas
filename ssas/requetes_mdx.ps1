# Requêtes MDX Q1 à Q7 sur le cube MOLAP Olist360 (ADOMD.NET) ; résultats dans docs\resultats\Qx.csv
param([string]$Serveur = 'localhost\SQL2025MD')
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\amo.ps1"
$sortie = Join-Path (Split-Path $PSScriptRoot -Parent) 'docs\resultats'
New-Item -ItemType Directory -Force $sortie | Out-Null
$H = '[Temps].[Calendrier]'
$requetes = [ordered]@{
  'Q1a_CA_par_mois' = "SELECT {[Measures].[CA], [Measures].[CA EUR], [Measures].[Nb articles]} ON 0,
     NON EMPTY $H.[Mois].MEMBERS ON 1 FROM [Olist360] WHERE [Temps].[Année].&[2017] : [Temps].[Année].&[2018]"
  'Q1b_CA_par_categorie_annee' = "SELECT NON EMPTY [Temps].[Année].&[2017] : [Temps].[Année].&[2018] ON 0,
     TOPCOUNT([Produit].[Catégorie].[Catégorie].MEMBERS, 10, [Measures].[CA]) ON 1 FROM [Olist360] WHERE [Measures].[CA]"
  'Q2_categorie_dominante_par_etat' = "WITH MEMBER [Measures].[Part du CA de l'État] AS
       [Measures].[CA] / ([Measures].[CA], [Produit].[Catégorie].[All]), FORMAT_STRING = 'Percent'
     SELECT {[Measures].[CA], [Measures].[Part du CA de l'État]} ON 0,
     GENERATE([Géographie].[État].[État].MEMBERS,
              TOPCOUNT([Géographie].[État].CURRENTMEMBER * [Produit].[Catégorie].[Catégorie].MEMBERS, 1, [Measures].[CA])) ON 1
     FROM [Olist360]"
  'Q3a_delai_retard_par_etat' = "SELECT {[Measures].[Nb livraisons], [Measures].[Délai moyen (j)], [Measures].[Retard moyen (j)], [Measures].[Taux de retard]} ON 0,
     NON EMPTY ORDER([Géographie].[État].[État].MEMBERS, [Measures].[Taux de retard], BDESC) ON 1 FROM [Olist360]"
  'Q3b_vendeurs_plus_en_retard' = "SELECT {[Measures].[Nb livraisons], [Measures].[Délai moyen (j)], [Measures].[Taux de retard]} ON 0,
     TOPCOUNT(FILTER([Vendeur].[Vendeur].[Vendeur].MEMBERS, [Measures].[Nb livraisons] >= 100), 10, [Measures].[Taux de retard]) ON 1
     FROM [Olist360]"
  'Q4_note_selon_retard' = "SELECT {[Measures].[Nb livraisons], [Measures].[Nb avis], [Measures].[Note moyenne]} ON 0,
     NON EMPTY [Profil Livraison].[Tranche de retard].[Tranche de retard].MEMBERS ON 1 FROM [Olist360]"
  'Q5_modes_paiement' = "WITH MEMBER [Measures].[Part de la valeur] AS [Measures].[Valeur payée] / ([Measures].[Valeur payée], [Paiement].[Type de paiement].[All]), FORMAT_STRING = 'Percent'
     SELECT {[Measures].[Nb paiements], [Measures].[Valeur payée], [Measures].[Part de la valeur], [Measures].[Échéances moyennes]} ON 0,
     NON EMPTY ORDER([Paiement].[Type de paiement].[Type de paiement].MEMBERS, [Measures].[Valeur payée], BDESC) ON 1 FROM [Olist360]"
  'Q6_top_vendeurs' = "SELECT {[Measures].[CA], [Measures].[Nb articles], [Measures].[Taux de retard], [Measures].[Retard moyen (j)], [Measures].[Note moyenne]} ON 0,
     TOPCOUNT([Vendeur].[Vendeur].[Vendeur].MEMBERS, 10, [Measures].[CA]) ON 1 FROM [Olist360]"
  'Q7_pluie_et_retard' = "SELECT {[Measures].[Nb livraisons], [Measures].[Pluie moyenne (mm)], [Measures].[Taux de retard], [Measures].[Retard moyen (j)], [Measures].[Délai moyen (j)]} ON 0,
     NON EMPTY [Profil Livraison].[Tranche de pluie].[Tranche de pluie].MEMBERS ON 1 FROM [Olist360]"
}
$cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=$Serveur;Catalog=Olist360")
$cn.Open()
foreach ($nom in $requetes.Keys) {
    $cmd = $cn.CreateCommand(); $cmd.CommandText = $requetes[$nom]
    $t0 = Get-Date
    $cs = $cmd.ExecuteCellSet()
    $ms = ((Get-Date) - $t0).TotalMilliseconds
    $cols = @($cs.Axes[0].Set.Tuples | ForEach-Object { ($_.Members | ForEach-Object { $_.Caption }) -join ' / ' })
    $lignes = New-Object System.Collections.Generic.List[string]
    $lignes.Add((@('Membre') + $cols | ForEach-Object { '"' + $_.Replace('"', '""') + '"' }) -join ';')
    $i = 0
    foreach ($tu in $cs.Axes[1].Set.Tuples) {
        $lib = ($tu.Members | ForEach-Object { $_.Caption }) -join ' / '
        $vals = for ($j = 0; $j -lt $cols.Count; $j++) { $cs.Cells[$j, $i].FormattedValue }
        $lignes.Add((@($lib) + $vals | ForEach-Object { '"' + ([string]$_).Replace('"', '""') + '"' }) -join ';')
        $i++
    }
    [IO.File]::WriteAllLines("$sortie\$nom.csv", $lignes, (New-Object Text.UTF8Encoding($true)))
    [IO.File]::WriteAllText("$PSScriptRoot\mdx\$nom.mdx", $requetes[$nom], (New-Object Text.UTF8Encoding($true)))
    "{0,-34} {1,4} lignes  {2,6:N0} ms" -f $nom, $i, $ms
}
$cn.Close()
