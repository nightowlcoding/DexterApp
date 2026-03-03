$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "== Deploy push helper ==" -ForegroundColor Cyan

# Run preflight checks first
& (Join-Path $Root "deploy_check.ps1")
if ($LASTEXITCODE -ne 0) {
    Write-Host "Preflight failed. Push aborted." -ForegroundColor Red
    exit 1
}

# Ensure git repo exists
$insideRepo = git rev-parse --is-inside-work-tree 2>$null
if (-not $insideRepo) {
    Write-Host "Not a git repository. Run git init first." -ForegroundColor Red
    exit 1
}

# Stage and commit if there are changes
$status = git status --porcelain
if ($status) {
    git add .
    $statusAfterAdd = git status --porcelain
    if ($statusAfterAdd) {
        git commit -m "Update deployment files"
    }
}

# Confirm remote exists
$remote = ""
try {
    $remote = (git remote get-url origin 2>$null).Trim()
} catch {
    $remote = ""
}

if (-not $remote) {
    Write-Host "No remote named 'origin' configured." -ForegroundColor Yellow
    Write-Host "Add one with:" -ForegroundColor Yellow
    Write-Host "git remote add origin https://github.com/<user>/<repo>.git" -ForegroundColor Yellow
    exit 1
}

git push -u origin main
if ($LASTEXITCODE -eq 0) {
    Write-Host "Push complete. Railway can auto-deploy from GitHub." -ForegroundColor Green
    exit 0
}

Write-Host "Push failed. Check authentication or remote URL." -ForegroundColor Red
exit 1
