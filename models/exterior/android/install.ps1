# Run from the extracted repository. Local copy only. No downloads or app edits.
[CmdletBinding(SupportsShouldProcess)]
param([Parameter(Mandatory=$true)][string]$ProjectRoot)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $ProjectRoot).Path
$main = Join-Path $root 'app/src/main'
$pkg = Join-Path $main 'java/com/chongqing/carinfo/dms'
$assets = Join-Path $main 'assets'
foreach ($required in 'YoloDetector.java','Detection.java','DmsMonitor.java') {
    if (-not (Test-Path -LiteralPath (Join-Path $pkg $required) -PathType Leaf)) {
        throw "Cannot find $required in $pkg. Select the RC1 Android project root or install manually."
    }
}
$items = @()
foreach ($name in 'helmet11.onnx','road_user11.onnx','road_hazard11.onnx') {
    $src = Join-Path (Split-Path -Parent $PSScriptRoot) $name
    $expected = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS') |
        Where-Object { $_.EndsWith("  $name") })
    if (-not $expected -or $expected -ne "$((Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash)  $name") {
        throw "Unexpected model checksum: $name"
    }
    $items += [pscustomobject]@{Source=$src; Target=(Join-Path $assets $name)}
}
foreach ($name in 'ExteriorAlerts','ExteriorDetector','ExteriorHelmet','ExteriorPipeline','ExteriorTtc') {
    $items += [pscustomobject]@{Source=(Join-Path $PSScriptRoot "java/$name.java"); Target=(Join-Path $pkg "$name.java")}
}
# Validate the entire plan before copying. Existing different files are never replaced.
$pending = @()
foreach ($item in $items) {
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $item.Source).Hash
    if (Test-Path -LiteralPath $item.Target) {
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $item.Target).Hash -ne $hash) {
            throw "Conflict. Compare manually: $($item.Target)"
        }
    } else {
        $pending += $item
    }
}
foreach ($item in $pending) {
    if ($PSCmdlet.ShouldProcess($item.Target, 'Copy exterior integration file')) {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($item.Target))
        [IO.File]::Copy($item.Source, $item.Target, $false)
        Write-Output "Copied $($item.Target)"
    }
}
Write-Output 'Next: connect ExteriorPipeline to AdasController as described in README.md.'
