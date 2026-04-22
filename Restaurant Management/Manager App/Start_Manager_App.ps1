# Manager App Launcher (PowerShell)
# This script uses the shared AIO-Python\venv and starts the Manager App

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  Manager App - Starting..." -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host ""

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptDir
$rootDir = (Resolve-Path (Join-Path $scriptDir "..\..")).Path
$pythonExe = Join-Path $rootDir "venv\Scripts\python.exe"

if (-not (Test-Path $pythonExe)) {
    Write-Host "Shared venv not found. Creating at $rootDir\venv ..." -ForegroundColor Yellow
    try {
        py -3 -m venv (Join-Path $rootDir "venv")
    } catch {
        python -m venv (Join-Path $rootDir "venv")
    }
}

if (-not (Test-Path $pythonExe)) {
    Write-Host "ERROR: Could not find or create shared venv at $rootDir\venv" -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit 1
}

& $pythonExe -m pip install --upgrade pip | Out-Null
$rootRequirements = Join-Path $rootDir "requirements.txt"
if (Test-Path $rootRequirements) {
    & $pythonExe -m pip install -r $rootRequirements
}

# Start the application
Write-Host ""
Write-Host "Starting Flask server..." -ForegroundColor Green
Write-Host ""
Write-Host "Once started, open your browser to: " -NoNewline
Write-Host "http://127.0.0.1:8000" -ForegroundColor Green
Write-Host ""
Write-Host "Press Ctrl+C to stop the server" -ForegroundColor Yellow
Write-Host ""

try {
    & $pythonExe manager_app.py
} catch {
    Write-Host ""
    Write-Host "ERROR: Application failed to start!" -ForegroundColor Red
    Write-Host "Check the error messages above." -ForegroundColor Red
    Write-Host ""
    Read-Host "Press Enter to exit"
}
