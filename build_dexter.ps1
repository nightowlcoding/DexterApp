$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$specPath = Join-Path $projectRoot 'dexterAI.spec'
$venvPython = Join-Path $projectRoot 'venv\Scripts\python.exe'

$pythonCandidates = @()
if (Test-Path $venvPython) {
    $pythonCandidates += $venvPython
}
$pythonCandidates += 'python'

$pythonExe = $null
foreach ($candidate in $pythonCandidates) {
    try {
        & $candidate -m PyInstaller --version | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $pythonExe = $candidate
            break
        }
    } catch {
    }
}

if (-not $pythonExe) {
    throw 'PyInstaller is not installed in an accessible Python environment. Install it with: python -m pip install pyinstaller'
}

Write-Host "Using Python:" $pythonExe

Push-Location $projectRoot
try {
    & $pythonExe -m PyInstaller --noconfirm $specPath
    if ($LASTEXITCODE -ne 0) {
        throw 'PyInstaller build failed.'
    }
    Write-Host 'Build complete. Output folder:' (Join-Path $projectRoot 'dist\DexterAI')
} finally {
    Pop-Location
}