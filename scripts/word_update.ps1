# Open a Word file, update its contents lists and caption fields, save it, and export a PDF beside it for checking.
#   powershell -NoProfile -ExecutionPolicy Bypass -File word_update.ps1 C:\full\path\report.docx
param([Parameter(Mandatory = $true)][string]$File)
$f = (Resolve-Path $File).Path
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0
try {
  $d = $w.Documents.Open($f, $false, $false, $false)
  [void]$d.Fields.Update()
  foreach ($t in $d.TablesOfContents) { $t.Update() }
  foreach ($t in $d.TablesOfFigures) { $t.Update() }
  $d.Repaginate()
  foreach ($t in $d.TablesOfContents) { $t.UpdatePageNumbers() }
  foreach ($t in $d.TablesOfFigures) { $t.UpdatePageNumbers() }
  $d.Save()
  $pdf = [IO.Path]::ChangeExtension($f, '.pdf')
  $d.ExportAsFixedFormat($pdf, 17)
  "{0} pages, {1}" -f $d.ComputeStatistics(2), $pdf
  $d.Close($false)
} finally { $w.Quit() }
