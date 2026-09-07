param(
    [string]$ServiceTaskName = "H3_ComfyUI_Service",
    [string]$HealthUrl = "http://127.0.0.1:8188/h3_easy/app",
    [int]$FailureThreshold = 3,
    [int]$StartupGraceMinutes = 10
)

$ErrorActionPreference = "Stop"
$runtimeRoot = "F:\ai\video\comfyui"
$logDirectory = Join-Path $runtimeRoot "logs"
$statePath = Join-Path $logDirectory "h3-watchdog-state.json"
$watchdogLog = Join-Path $logDirectory "h3-watchdog.log"
$processPattern = "(?i)\bmain\.py\b.*(?:--port\s+8188|--port=8188)"

New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

function Write-WatchdogLog {
    param([string]$Message)

    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -LiteralPath $watchdogLog -Value "[$timestamp] $Message" -Encoding utf8
}

function Read-FailureCount {
    if (-not (Test-Path -LiteralPath $statePath)) {
        return 0
    }

    try {
        $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
        return [Math]::Max(0, [int]$state.failures)
    }
    catch {
        Write-WatchdogLog "Ignoring unreadable watchdog state: $($_.Exception.Message)"
        return 0
    }
}

function Write-FailureCount {
    param([int]$Count)

    @{
        failures = $Count
        updatedAt = [DateTimeOffset]::Now.ToString("o")
    } | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding utf8
}

function Get-H3Processes {
    @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -eq "python.exe" -and $_.CommandLine -match $processPattern
    })
}

function Start-H3Task {
    Start-ScheduledTask -TaskName $ServiceTaskName
    Write-FailureCount 0
    Write-WatchdogLog "Started scheduled task '$ServiceTaskName'."
}

try {
    $response = Invoke-WebRequest -UseBasicParsing -Uri $HealthUrl -TimeoutSec 15
    if ($response.StatusCode -eq 200) {
        if ((Read-FailureCount) -ne 0) {
            Write-FailureCount 0
            Write-WatchdogLog "Health check recovered."
        }
        exit 0
    }
}
catch {
    $healthError = $_.Exception.Message
}

$serviceTask = Get-ScheduledTask -TaskName $ServiceTaskName -ErrorAction SilentlyContinue
if (-not $serviceTask) {
    Write-WatchdogLog "Scheduled task '$ServiceTaskName' does not exist."
    exit 2
}

$h3Processes = Get-H3Processes
if ($h3Processes.Count -eq 0) {
    Start-H3Task
    exit 0
}

$youngestStartedAt = $h3Processes |
    ForEach-Object {
        if ($_.CreationDate -is [datetime]) {
            [datetime]$_.CreationDate
        }
        else {
            [Management.ManagementDateTimeConverter]::ToDateTime([string]$_.CreationDate)
        }
    } |
    Sort-Object -Descending |
    Select-Object -First 1

if ($youngestStartedAt -and $youngestStartedAt -gt (Get-Date).AddMinutes(-$StartupGraceMinutes)) {
    Write-WatchdogLog "Health check unavailable during startup grace period."
    exit 0
}

$failureCount = (Read-FailureCount) + 1
Write-FailureCount $failureCount
Write-WatchdogLog "Health check failed ($failureCount/$FailureThreshold): $healthError"

if ($failureCount -lt $FailureThreshold) {
    exit 1
}

if ($serviceTask.State -eq "Running") {
    Stop-ScheduledTask -TaskName $ServiceTaskName
    Start-Sleep -Seconds 3
}

$survivors = Get-H3Processes
foreach ($process in $survivors) {
    Write-WatchdogLog "Stopping unresponsive H3 process PID $($process.ProcessId)."
    Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue
}

Start-H3Task
Write-WatchdogLog "Restarted H3 after $FailureThreshold consecutive health-check failures."
exit 0
