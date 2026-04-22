$ErrorActionPreference = 'Stop'

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  iPhone Photo Downloader - Starting..." -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host ""

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonExe = Join-Path $repoRoot 'venv\Scripts\python.exe'
$appPath = Join-Path $repoRoot 'Tools\iphonedatadown.py'

if (-not (Test-Path $pythonExe)) {
    Write-Host 'Shared venv not found. Creating one...' -ForegroundColor Yellow
    try {
        py -3 -m venv (Join-Path $repoRoot 'venv')
    } catch {
        python -m venv (Join-Path $repoRoot 'venv')
    }
}

if (-not (Test-Path $pythonExe)) {
    Write-Host 'ERROR: Could not create the shared venv.' -ForegroundColor Red
    Read-Host 'Press Enter to exit'
    exit 1
}

Write-Host 'Checking required packages...' -ForegroundColor Cyan
& $pythonExe -m pip install --upgrade pip | Out-Null
$requirementsPath = Join-Path $repoRoot 'requirements.txt'
if (Test-Path $requirementsPath) {
    & $pythonExe -m pip install -r $requirementsPath | Out-Null
}

Write-Host 'Launching desktop app...' -ForegroundColor Green
& $pythonExe $appPath gui