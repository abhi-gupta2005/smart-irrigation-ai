# Smart Irrigation - runs ONE server in the current window. Used by start.ps1.
#
#   run-server.ps1 -Target backend  [-Dev]     FastAPI on http://127.0.0.1:8000
#   run-server.ps1 -Target frontend [-Dev]     web app on http://localhost:3000
param(
    [Parameter(Mandatory = $true)][ValidateSet("backend", "frontend")][string]$Target,
    [switch]$Dev
)
$ErrorActionPreference = "Stop"
$IsWin = ($env:OS -eq "Windows_NT")
$Root = (Resolve-Path (Join-Path $PSScriptRoot (Join-Path ".." ".."))).Path
function Combine { return [System.IO.Path]::Combine([string[]]$args) }

try { $Host.UI.RawUI.WindowTitle = "Smart Irrigation - $Target (close this window to stop it)" } catch { }

if ($Target -eq "backend") {
    $Py = Combine $Root ".venv" "bin" "python"
    if ($IsWin) { $Py = Combine $Root ".venv" "Scripts" "python.exe" }
    Set-Location (Combine $Root "backend")
    $uvicornArgs = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000")
    if ($Dev) { $uvicornArgs += "--reload" }
    & $Py @uvicornArgs
} else {
    $Npm = "npm"
    if ($IsWin) { $Npm = "npm.cmd" }
    $script = "start"
    if ($Dev) { $script = "dev" }
    Set-Location (Combine $Root "frontend")
    & $Npm run $script
}
Write-Host ""
Write-Host "The $Target server has stopped (exit code $LASTEXITCODE)." -ForegroundColor Yellow
