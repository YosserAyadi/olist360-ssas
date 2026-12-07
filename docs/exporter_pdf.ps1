# Exporte le rapport Word en PDF (Word installé requis). Usage : powershell -File docs/exporter_pdf.ps1
$docx = Join-Path $PSScriptRoot 'Mini_rapport_projet_BI_Olist360.docx'
$pdf = [IO.Path]::ChangeExtension($docx, '.pdf')
$w = New-Object -ComObject Word.Application; $w.Visible = $false
try { $d = $w.Documents.Open($docx, $false, $true); $d.ExportAsFixedFormat($pdf, 17); $d.Close($false) } finally { $w.Quit() }
$pdf
