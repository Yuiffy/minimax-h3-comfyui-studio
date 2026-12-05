param(
    [string]$InstallRoot = 'F:\ai\video',
    [int]$Port = 8188,
    [string]$Vram = '12gb'
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $InstallRoot 'tela-runtime\studio-venv\Scripts\python.exe'
$exe = Join-Path $InstallRoot 'tela-release-v0.4.10\bin\tela.exe'
$models = Join-Path $InstallRoot 'tela-runtime\models'
$data = Join-Path $InstallRoot 'tela-runtime\studio-data'
$app = Join-Path (Split-Path $PSScriptRoot -Parent) 'tela_studio.py'
$healthUrl = "http://127.0.0.1:$Port/health"
try { $status = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2 -NoProxy } catch { $status = $null }
if ($status.backend -eq 'tela') {
    Write-Output "Tela Studio is running at http://127.0.0.1:$Port/h3_easy/app"
    return
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use. Stop the previous Studio service or specify another port."
}
foreach ($path in @($python, $exe, $app)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "File missing: $path" }
}
$logs = Join-Path $InstallRoot 'logs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stdout = Join-Path $logs "tela-studio-$stamp.stdout.log"
$stderr = Join-Path $logs "tela-studio-$stamp.stderr.log"
$arguments = @($app, '--exe', $exe, '--models', $models, '--data', $data, '--port', "$Port", '--vram', $Vram)
$quoted = @($arguments | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } })
$process = Start-Process -FilePath $python -ArgumentList $quoted -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    if ($process.HasExited) { throw "Tela Studio exited. See $stderr" }
    try {
        $status = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2 -NoProxy
        if ($status.backend -eq 'tela') {
            Write-Output "Tela Studio at http://127.0.0.1:$Port/h3_easy/app (PID $($process.Id))"
            return
        }
    } catch {
        if ($attempt -eq 39) { throw }
    }
    Start-Sleep -Milliseconds 250
}
throw "Tela Studio did not become reachable. See $stderr"
