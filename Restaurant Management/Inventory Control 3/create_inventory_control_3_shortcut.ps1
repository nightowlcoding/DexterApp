$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspaceRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)
$launcherPath = Join-Path $scriptDir 'inventory_control3_launcher.py'
$iconPath = Join-Path $scriptDir 'inventory_control3_icon.ico'

$pythonCandidates = @(
    (Join-Path $workspaceRoot 'venv\Scripts\pythonw.exe'),
    (Join-Path $scriptDir 'venv\Scripts\pythonw.exe')
)

$pythonwPath = $pythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $pythonwPath) {
    throw 'Could not find pythonw.exe. Expected a virtual environment in the workspace root or this app folder.'
}

if (-not (Test-Path $launcherPath)) {
    throw "Launcher not found: $launcherPath"
}

$desktopPath = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktopPath 'Inventory Control 3.lnk'

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonwPath
$shortcut.Arguments = '"' + $launcherPath + '"'
$shortcut.WorkingDirectory = $scriptDir
$shortcut.Description = 'Launch Inventory Control 3 with splash screen and browser auto-open'
if (Test-Path $iconPath) {
    $shortcut.IconLocation = $iconPath
} else {
    $shortcut.IconLocation = "$env:SystemRoot\System32\SHELL32.dll,137"
}
$shortcut.Save()

Write-Host "Desktop shortcut created: $shortcutPath"