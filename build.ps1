# Builds the standalone YALCSB folder (src\dist). Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File .\build.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$src = Join-Path $root "src"
$dist = Join-Path $src "dist"
$python = Join-Path $root ".venv\Scripts\python.exe"

function Assert-LastExit($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)." }
}

# A running copy locks files in dist
if (Get-Process yalcsb, yalcsb_themes, yalcsb_cloud, yalcsbc -ErrorAction SilentlyContinue) {
    throw "YALCSB is running. Quit it from the tray, then run this again."
}

if (-not (Test-Path $python)) {
    Write-Host "Creating virtual environment..."
    py -3.14 -m venv (Join-Path $root ".venv")
    Assert-LastExit "Creating the virtual environment (is Python 3.14 installed?)"
}

Write-Host "Installing dependencies..."
& $python -m pip install --quiet -e "$root[packaging]"
Assert-LastExit "Installing dependencies (Git must be installed)"

if (Test-Path $dist) { Remove-Item $dist -Recurse -Force }

Write-Host "Building..."
Push-Location $src
try {
    & $python build.py build_exe
    Assert-LastExit "The build"
} finally {
    Pop-Location
}

if (-not (Test-Path (Join-Path $dist "yalcsb.exe"))) { throw "Build finished but yalcsb.exe is missing." }
Write-Host "Done: $dist" -ForegroundColor Green
