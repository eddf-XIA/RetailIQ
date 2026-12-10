# Render the RetailIQ deck with Microsoft PowerPoint: one PNG per slide plus a PDF export.
#   powershell -ExecutionPolicy Bypass -File Scripts/tools/render_presentation.ps1 [-Pptx <path>] [-OutDir <dir>]
param(
    [string]$Pptx = "Docs/presentation/RetailIQ_Final_Presentation.pptx",
    [string]$OutDir = "Docs/presentation/rendered"
)
$ErrorActionPreference = "Stop"
$pptxPath = (Resolve-Path $Pptx).Path
New-Item -ItemType Directory -Force $OutDir | Out-Null
$outPath = (Resolve-Path $OutDir).Path
$app = New-Object -ComObject PowerPoint.Application
try {
    # Open read-only, untitled, without a window
    $pres = $app.Presentations.Open($pptxPath, $true, $false, $false)
    $i = 0
    foreach ($slide in $pres.Slides) {
        $i++
        $slide.Export((Join-Path $outPath ("slide_{0:D2}.png" -f $i)), "PNG", 1600, 900)
    }
    $pdf = [System.IO.Path]::ChangeExtension($pptxPath, ".pdf")
    $pres.SaveAs($pdf, 32)  # ppSaveAsPDF
    $pres.Close()
    Write-Output "Rendered $i slides to $outPath and $pdf"
}
finally {
    $app.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null
}
