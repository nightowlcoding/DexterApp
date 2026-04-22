$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonExe = Join-Path $repoRoot 'venv\Scripts\python.exe'
$appPath = Join-Path $repoRoot 'Tools\billaverage_streamlit.py'

if (-not (Test-Path $pythonExe)) {
    Write-Host 'Virtual environment not found. Creating venv...' -ForegroundColor Yellow
    py -3 -m venv (Join-Path $repoRoot 'venv')
}

Write-Host 'Checking required packages...' -ForegroundColor Cyan
$check = & $pythonExe -c "import streamlit, pandas, openpyxl, pyarrow"
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Installing/updating required packages...' -ForegroundColor Yellow
    & $pythonExe -m pip install --upgrade pip
    & $pythonExe -m pip install -r (Join-Path $repoRoot 'requirements.txt')
}

Write-Host 'Starting Expense Budget Analyzer...' -ForegroundColor Green
Write-Host 'If the browser does not open, go to: http://localhost:8501' -ForegroundColor Yellow

$streamlitArgs = @('-m', 'streamlit', 'run', $appPath)
$process = Start-Process -FilePath $pythonExe -ArgumentList $streamlitArgs -WorkingDirectory $repoRoot -NoNewWindow -PassThru
Start-Process 'http://localhost:8501' | Out-Null
Wait-Process -Id $process.Id
