# Charge AMO / ADOMD.NET 17 (livrés avec SSMS 22). Le module PowerShell SqlServer embarque une AMO trop ancienne
# qui refuse l'édition « StandardDeveloper64 » de SQL Server 2025.
$ide = 'C:\Program Files\Microsoft SQL Server Management Studio 22\Release\Common7\IDE'
foreach ($dll in 'Microsoft.AnalysisServices.Core.dll', 'Microsoft.AnalysisServices.dll', 'Microsoft.AnalysisServices.AdomdClient.dll') {
    try { Add-Type -Path (Join-Path $ide $dll) -ErrorAction Stop } catch [System.Reflection.ReflectionTypeLoadException] { }
}
