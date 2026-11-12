# Smart Irrigation - run the Python test suites.
#
#   powershell -ExecutionPolicy Bypass -File deployment\scripts\run-tests.ps1
#
# Runs the backend tests (on a temporary SQLite database) and the AI-engine tests. The firmware
# host tests and the MQTT broker integration tests need g++ / mosquitto / openssl; run those
# with deployment/scripts/run-tests.sh under WSL or Linux (see docs/TESTING.md).
$ErrorActionPreference = "Stop"
$IsWin = ($env:OS -eq "Windows_NT")
$Root = (Resolve-Path (Join-Path $PSScriptRoot (Join-Path ".." ".."))).Path
function Combine { return [System.IO.Path]::Combine([string[]]$args) }

$Py = Combine $Root ".venv" "bin" "python"
if ($IsWin) { $Py = Combine $Root ".venv" "Scripts" "python.exe" }
if (-not (Test-Path $Py)) {
    Write-Host "The Python environment is missing. Run setup first (double-click setup.bat)." -ForegroundColor Red
    exit 1
}
$Failed = $false

Write-Host "== Backend tests ==" -ForegroundColor Green
Push-Location (Combine $Root "backend")
try {
    & $Py -m pytest
    if ($LASTEXITCODE -ne 0) { $Failed = $true }
} finally {
    Pop-Location
}

Write-Host "== AI engine tests ==" -ForegroundColor Green
Push-Location $Root
try {
    & $Py -m pytest -q (Combine "ai_engine" "tests")
    if ($LASTEXITCODE -ne 0) { $Failed = $true }
} finally {
    Pop-Location
}

if ($Failed) {
    Write-Host "Some tests failed." -ForegroundColor Red
    exit 1
}
Write-Host "All Python tests passed." -ForegroundColor Green
