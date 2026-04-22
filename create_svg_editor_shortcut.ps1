$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcherPath = Join-Path $repoRoot 'run_svg_editor.bat'
$iconPrimary = Join-Path $repoRoot 'offline_png_to_svg\svg_editor_icon.ico'
$iconFallback = Join-Path $repoRoot 'PDFOrderSorter\us_foods_icon.ico'

if (-not (Test-Path $launcherPath)) {
    throw "Launcher not found: $launcherPath"
}

$desktopPath = [Environment]::GetFolderPath('Desktop')
if (-not $desktopPath -or -not (Test-Path $desktopPath)) {
    throw 'Could not resolve the Desktop folder on this machine.'
}

$shortcutPath = Join-Path $desktopPath 'SVG Prep Editor.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $launcherPath
$shortcut.WorkingDirectory = $repoRoot
$shortcut.Description = 'Launch SVG Prep Editor for background cleanup and SVG export.'
if (Test-Path $iconPrimary) {
    $shortcut.IconLocation = $iconPrimary
} elseif (Test-Path $iconFallback) {
    $shortcut.IconLocation = $iconFallback
} else {
    $shortcut.IconLocation = "$env:SystemRoot\System32\SHELL32.dll,137"
}
$shortcut.Save()

Write-Host "Created desktop shortcut: $shortcutPath"
