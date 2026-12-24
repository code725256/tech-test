# Экспорт PPTX/DOCX в PDF через установленные Microsoft PowerPoint / Word.
#   powershell -ExecutionPolicy Bypass -File tools\office_pdf.ps1 <вход.pptx|docx> <выход.pdf>
param([Parameter(Mandatory = $true)][string]$In, [Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = "Stop"
$In = (Resolve-Path -LiteralPath $In).Path
$Out = [System.IO.Path]::GetFullPath($Out)
if ($In.ToLower().EndsWith(".pptx")) {
    $app = New-Object -ComObject PowerPoint.Application
    try {
        $pres = $app.Presentations.Open($In, $true, $false, $false)  # только чтение, без окна
        $pres.SaveAs($Out, 32)  # 32 = ppSaveAsPDF
        $pres.Close()
    } finally { $app.Quit() }
} elseif ($In.ToLower().EndsWith(".docx")) {
    $app = New-Object -ComObject Word.Application
    $app.Visible = $false
    try {
        $doc = $app.Documents.Open($In, $false, $true)
        $doc.Fields.Update() | Out-Null
        $doc.ExportAsFixedFormat($Out, 17)  # 17 = wdExportFormatPDF
        $doc.Close($false)
    } finally { $app.Quit() }
} else { throw "Поддерживаются только .pptx и .docx" }
Write-Output "PDF: $Out"
