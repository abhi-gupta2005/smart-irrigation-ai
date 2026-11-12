# Smart Irrigation - start the backend and the web application.
#
#   Windows:  double-click start.bat
#             or:  powershell -ExecutionPolicy Bypass -File deployment\scripts\start.ps1 [-Dev] [-NoBrowser]
#
#   -Dev        hot reload while editing code (slower first page load)
#   -NoBrowser  do not open the browser when the servers are ready
#
# On Windows each server gets its own console window; close a window to stop that server.
# Executed with PowerShell 7 on Linux during development; the separate console windows and
# the automatic browser start are Windows-only and were not exercised there.
param([switch]$Dev, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$IsWin = ($env:OS -eq "Windows_NT")
$Root = (Resolve-Path (Join-Path $PSScriptRoot (Join-Path ".." ".."))).Path
function Combine { return [System.IO.Path]::Combine([string[]]$args) }

# Programs installed a moment ago (Node.js by setup, for example) are not on the PATH of a
# window that was already open. Add what Windows has registered since, without dropping
# anything this window already has.
function Update-SessionPath {
    if (-not $IsWin) { return }
    $entries = @($env:Path -split ";" | Where-Object { $_ })
    $registered = @([Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User")) -join ";"
    foreach ($entry in ($registered -split ";")) {
        if ($entry -and ($entries -notcontains $entry)) { $entries += $entry }
    }
    if ($env:ProgramFiles) {
        $node = Join-Path $env:ProgramFiles "nodejs"
        if ((Test-Path $node) -and ($entries -notcontains $node) -and ($entries -notcontains ($node + "\"))) { $entries += $node }
    }
    $env:Path = $entries -join ";"
}
Update-SessionPath

$Py = Combine $Root ".venv" "bin" "python"
if ($IsWin) { $Py = Combine $Root ".venv" "Scripts" "python.exe" }
if (-not (Test-Path $Py)) {
    Write-Host "The Python environment is missing. Run setup first (double-click setup.bat)." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Combine $Root "backend" ".env"))) {
    Write-Host "backend/.env is missing. Run setup first (double-click setup.bat)." -ForegroundColor Red
    exit 1
}
if (-not $Dev -and -not (Test-Path (Combine $Root "frontend" ".next" "BUILD_ID"))) {
    Write-Host "The web application has not been built yet. Run setup first (double-click setup.bat)." -ForegroundColor Red
    exit 1
}

function Test-Url([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
        return ($response.StatusCode -eq 200)
    } catch {
        return $false
    }
}
function Wait-Url([string]$Url, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Url $Url) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

$PsExe = (Get-Process -Id $PID).Path
$Runner = Join-Path $PSScriptRoot "run-server.ps1"
function Start-Server([string]$Target) {
    # The script path is quoted so that folder names with spaces work.
    $list = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ('"' + $Runner + '"'), "-Target", $Target)
    if ($Dev) { $list += "-Dev" }
    if ($IsWin) { $list = @("-NoExit") + $list }   # keep the window open so that errors stay readable
    Start-Process -FilePath $PsExe -ArgumentList $list | Out-Null
}

$BackendUrl = "http://127.0.0.1:8000/health"
$FrontendUrl = "http://localhost:3000/login"

if (Test-Url $BackendUrl) {
    Write-Host "The backend is already running."
} else {
    Write-Host "Starting the backend ..."
    Start-Server "backend"
}
if (Test-Url $FrontendUrl) {
    Write-Host "The web application is already running."
} else {
    Write-Host "Starting the web application ..."
    Start-Server "frontend"
}

Write-Host "Waiting for both servers ..."
$backendReady = Wait-Url $BackendUrl 90
$frontendReady = Wait-Url $FrontendUrl 120
Write-Host ""
if ($backendReady) { Write-Host "Backend:  http://localhost:8000   (API documentation: http://localhost:8000/docs)" -ForegroundColor Green }
else { Write-Host "The backend did not answer within 90 seconds. Look at its window for the error." -ForegroundColor Red }
if ($frontendReady) { Write-Host "Web app:  http://localhost:3000" -ForegroundColor Green }
else { Write-Host "The web application did not answer within 2 minutes. Look at its window for the error." -ForegroundColor Red }

if ($backendReady -and $frontendReady) {
    if ($IsWin -and -not $NoBrowser) { Start-Process "http://localhost:3000" }
    exit 0
}
exit 1
