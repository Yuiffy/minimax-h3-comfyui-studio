$ErrorActionPreference = "Stop"

$startupFile = "F:\ai\video\comfyui\start_comfyui_video.bat"
if (-not (Test-Path -LiteralPath $startupFile)) {
    throw "ComfyUI startup file not found: $startupFile"
}

$lines = @(Get-Content -LiteralPath $startupFile)
$mainIndex = -1
for ($index = 0; $index -lt $lines.Count; $index++) {
    if ($lines[$index] -match "main\.py") {
        $mainIndex = $index
        break
    }
}
if ($mainIndex -lt 0) {
    throw "ComfyUI main.py command not found in: $startupFile"
}

$safeOptions = @(
    @{ Flag = "--fast-disk"; Fragment = "--fast-disk" },
    @{ Flag = "--cache-none"; Fragment = "--cache-none" },
    @{ Flag = "--disable-pinned-memory"; Fragment = "--disable-pinned-memory" },
    @{ Flag = "--async-offload"; Fragment = "--async-offload 1" },
    @{ Flag = "--reserve-vram"; Fragment = "--reserve-vram 2" }
)
foreach ($option in $safeOptions) {
    if ($lines[$mainIndex] -notmatch [regex]::Escape($option.Flag)) {
        $lines[$mainIndex] += " " + $option.Fragment
    }
}
Set-Content -LiteralPath $startupFile -Value $lines -Encoding ascii
$safeArgs = ($safeOptions.Fragment -join " ")

Write-Output "COMFY_SAFETY_OK $startupFile"
Write-Output "ARGS $safeArgs"
Write-Output "Restart ComfyUI after the current queue is empty."
