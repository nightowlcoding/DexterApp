$ErrorActionPreference = "Stop"

Write-Host "== Railway deploy preflight ==" -ForegroundColor Cyan

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PythonExe = Join-Path $Root "venv\Scripts\python.exe"
$failed = $false

function Assert-Path {
    param(
        [string]$Path,
        [string]$Label
    )
    if (Test-Path $Path) {
        Write-Host "[OK] $Label" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Missing: $Label ($Path)" -ForegroundColor Red
        $script:failed = $true
    }
}

Assert-Path (Join-Path $Root "requirements.txt") "requirements.txt"
Assert-Path (Join-Path $Root "railway.json") "railway.json"
Assert-Path (Join-Path $Root "railway_manager_app.py") "railway_manager_app.py"
Assert-Path (Join-Path $Root "Restaurant Management\Manager App\manager_app.py") "manager_app.py"

if (Test-Path $PythonExe) {
    Write-Host "[OK] Python found at venv\\Scripts\\python.exe" -ForegroundColor Green
} else {
    Write-Host "[FAIL] Python not found at $PythonExe" -ForegroundColor Red
    Write-Host "      Activate/create venv before deploy checks." -ForegroundColor Yellow
    $failed = $true
}

if (-not $failed) {
    Write-Host "`n== Import and app checks ==" -ForegroundColor Cyan

    & $PythonExe -c "import flask, flask_login, flask_limiter, openpyxl, gunicorn; print('deps_ok')"
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] Required package imports" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Package import check failed" -ForegroundColor Red
        $failed = $true
    }

    & $PythonExe -c "import railway_manager_app; paths={r.rule for r in railway_manager_app.app.url_map.iter_rules()}; assert '/health' in paths; print('entrypoint_ok')"
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] Railway entrypoint and /health route" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Railway entrypoint check failed" -ForegroundColor Red
        $failed = $true
    }

    & $PythonExe -c "import os, railway_manager_app; print('company_data_ok' if os.path.isdir('company_data') else 'company_data_missing')"
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] company_data directory check" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] company_data check failed" -ForegroundColor Red
        $failed = $true
    }
}

Write-Host "`n== Result ==" -ForegroundColor Cyan
if ($failed) {
    Write-Host "Preflight failed. Fix the errors above before pushing." -ForegroundColor Red
    exit 1
} else {
    Write-Host "Preflight passed. Safe to push and deploy." -ForegroundColor Green
    exit 0
}
