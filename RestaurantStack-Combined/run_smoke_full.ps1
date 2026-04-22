$preferredPython = "c:/Users/arnol/OneDrive/Desktop/AIO-Python/Restaurant Management/Inventory Control 3/venv/Scripts/python.exe"
$pythonCmd = if (Test-Path $preferredPython) { $preferredPython } else { "python" }
$scriptPath = Join-Path $PSScriptRoot "_smoke_full.py"

Write-Host "Running full smoke test..." -ForegroundColor Cyan
& $pythonCmd -X utf8 $scriptPath
exit $LASTEXITCODE
