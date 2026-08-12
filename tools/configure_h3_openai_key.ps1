$ErrorActionPreference = "Stop"

$keyPath = "F:\ai\video\comfyui\secrets\h3_openai_api_key.txt"
$secureKey = Read-Host "Enter the OpenAI-compatible provider API key (input is hidden)" -AsSecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)

try {
    $plainKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer).Trim()
    if ([string]::IsNullOrWhiteSpace($plainKey)) {
        throw "API key cannot be empty"
    }
    $directory = Split-Path -Parent $keyPath
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    [IO.File]::WriteAllText($keyPath, $plainKey + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
}
finally {
    if ($pointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
    $plainKey = $null
}

Write-Host "API key saved to $keyPath"
Write-Host "No ComfyUI restart is needed. Return to the workflow and run it again."
