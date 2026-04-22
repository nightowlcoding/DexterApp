param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AppArgs
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$appPath = Join-Path $repoRoot 'PDFOrderSorter\UsFoodOrderReader.py'
$sharedVenvPython = Join-Path $repoRoot 'venv\Scripts\python.exe'
$inventoryControlPython = Join-Path $repoRoot 'Restaurant Management\Inventory Control 3\venv\Scripts\python.exe'

if (Test-Path $sharedVenvPython) {
    $pythonExe = $sharedVenvPython
} elseif (Test-Path $inventoryControlPython) {
    $pythonExe = $inventoryControlPython
} else {
    Write-Host 'Shared venv not found. Creating one...' -ForegroundColor Yellow
    try {
        py -3 -m venv (Join-Path $repoRoot 'venv')
    } catch {
        python -m venv (Join-Path $repoRoot 'venv')
    }
    $pythonExe = $sharedVenvPython
}

if (-not (Test-Path $pythonExe)) {
    throw 'Could not locate or create a Python environment.'
}

Write-Host 'Checking pandas dependency...' -ForegroundColor Cyan
& $pythonExe -c "import pandas" *> $null
if ($LASTEXITCODE -ne 0) {
    & $pythonExe -m pip install --upgrade pip | Out-Null
    & $pythonExe -m pip install pandas | Out-Null
}

Write-Host 'Starting Invoice Folder Reader...' -ForegroundColor Green
& $pythonExe $appPath @AppArgs