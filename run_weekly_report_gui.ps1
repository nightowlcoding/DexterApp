$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonExe = Join-Path $repoRoot 'venv\Scripts\python.exe'
$appPath = Join-Path $repoRoot 'weekly_report_gui\app.py'

if (-not (Test-Path $pythonExe)) {
    Write-Host 'Shared venv not found. Creating one...' -ForegroundColor Yellow
    try {
        py -3 -m venv (Join-Path $repoRoot 'venv')
    } catch {
        python -m venv (Join-Path $repoRoot 'venv')
    }
}

if (-not (Test-Path $pythonExe)) {
    throw 'Could not create the shared venv.'
}

Write-Host 'Checking required packages...' -ForegroundColor Cyan
& $pythonExe -m pip install --upgrade pip | Out-Null
& $pythonExe -m pip install -r (Join-Path $repoRoot 'requirements.txt') | Out-Null

Write-Host 'Starting Weekly Report Draft Builder...' -ForegroundColor Green
& $pythonExe $appPath