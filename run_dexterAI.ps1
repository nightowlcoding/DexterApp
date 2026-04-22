$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot 'venv\Scripts\python.exe'
$scriptPath = Join-Path $projectRoot 'Tools\dexterAI.py'

if (Test-Path $venvPython) {
    & $venvPython $scriptPath
} else {
    python $scriptPath
}