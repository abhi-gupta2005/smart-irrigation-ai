# Smart Irrigation - one-time setup.
#
#   Windows:  double-click setup.bat
#             or:  powershell -ExecutionPolicy Bypass -File deployment\scripts\setup.ps1
#
# What it does
#   1. Finds Python 3.11+ and Node.js 18+. On Windows, whatever is missing is installed with
#      winget (the Windows package manager) after asking you.
#   2. Creates the Python environment (.venv) and installs the backend and AI packages.
#   3. Writes backend\.env for the quick start (SQLite database + built-in device simulator).
#   4. Installs and builds the web application.
#
# Written for Windows PowerShell 5.1 and newer. It was executed end to end with PowerShell 7
# on Linux; the winget branch (installing Python / Node.js) could not be exercised there.
param(
    [switch]$Yes    # install missing prerequisites without asking
)
$ErrorActionPreference = "Stop"
$IsWin = ($env:OS -eq "Windows_NT")
$Root = (Resolve-Path (Join-Path $PSScriptRoot (Join-Path ".." ".."))).Path

function Combine { return [System.IO.Path]::Combine([string[]]$args) }
function Write-Step([string]$Text) { Write-Host ""; Write-Host $Text -ForegroundColor Green }
function Fail([string]$Text) { Write-Host ""; Write-Host "ERROR: $Text" -ForegroundColor Red; exit 1 }
function Assert-ExitCode([string]$What) {
    if ($LASTEXITCODE -ne 0) { Fail "$What failed (exit code $LASTEXITCODE). Scroll up for the reason." }
}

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
function Add-ToPath([string]$Dir) {
    if ($Dir -and (Test-Path $Dir) -and (($env:Path -split [IO.Path]::PathSeparator) -notcontains $Dir)) {
        $env:Path = $Dir + [IO.Path]::PathSeparator + $env:Path
    }
}

function Install-WithWinget([string]$Id, [string]$Name) {
    if (-not $IsWin) { return }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Host "winget (the Windows package manager) is not available on this computer." -ForegroundColor Yellow
        return
    }
    if (-not $Yes) {
        $answer = Read-Host "$Name is not installed. Install it now with winget? [Y/n]"
        if ($answer -and $answer.Trim().ToLower().StartsWith("n")) { return }
    }
    Write-Host "Installing $Name - a Windows permission prompt may appear ..."
    & winget install --id $Id -e --source winget --accept-package-agreements --accept-source-agreements
    Update-SessionPath
}

# Returns the version of a Python command, or $null. $Cmd = executable followed by its arguments.
function Get-PythonVersion([string[]]$Cmd) {
    $exe = $Cmd[0]
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $null }
    $rest = @()
    if ($Cmd.Length -gt 1) { $rest = $Cmd[1..($Cmd.Length - 1)] }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        # The Microsoft Store placeholder "python.exe" prints a hint and fails: treated as "not installed".
        $out = & $exe @rest -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
        return [version](([string]($out | Select-Object -Last 1)).Trim())
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Find-Python {
    $candidates = New-Object System.Collections.ArrayList
    if ($IsWin) {
        [void]$candidates.Add(@("py", "-3"))
        [void]$candidates.Add(@("python"))
        $patterns = @()
        if ($env:LOCALAPPDATA) { $patterns += (Combine $env:LOCALAPPDATA "Programs" "Python" "Python3*" "python.exe") }
        if ($env:ProgramFiles) { $patterns += (Combine $env:ProgramFiles "Python3*" "python.exe") }
        foreach ($pattern in $patterns) {
            Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue | Sort-Object FullName -Descending |
                ForEach-Object { [void]$candidates.Add(@($_.FullName)) }
        }
    } else {
        [void]$candidates.Add(@("python3"))
        [void]$candidates.Add(@("python"))
    }
    foreach ($cmd in $candidates) {
        $version = Get-PythonVersion $cmd
        if ($version -and $version -ge [version]"3.11") { return , $cmd }
    }
    return $null
}

function Get-NodeMajor {
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { return 0 }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & node --version 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return 0 }
        return [int](([string]($out | Select-Object -Last 1)).Trim().TrimStart("v").Split(".")[0])
    } catch {
        return 0
    } finally {
        $ErrorActionPreference = $previous
    }
}

Write-Host "Smart Irrigation - setup" -ForegroundColor Green
Write-Host "Project folder: $Root"

# ---- 1. prerequisites ------------------------------------------------------------------
Write-Step "[1/5] Checking Python and Node.js ..."
$Python = Find-Python
if ($null -eq $Python) {
    Install-WithWinget "Python.Python.3.13" "Python 3.13"
    $Python = Find-Python
}
if ($null -eq $Python) {
    Fail ("Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ " +
          "(tick 'Add python.exe to PATH'), then run this setup again.")
}
Write-Host ("      Python " + (Get-PythonVersion $Python) + "  (" + ($Python -join " ") + ")")

if ((Get-NodeMajor) -lt 18) {
    Install-WithWinget "OpenJS.NodeJS.LTS" "Node.js LTS"
    if ($IsWin -and $env:ProgramFiles) { Add-ToPath (Combine $env:ProgramFiles "nodejs") }
}
$NodeMajor = Get-NodeMajor
if ($NodeMajor -lt 18) {
    Fail "Node.js 18 or newer was not found. Install the LTS version from https://nodejs.org/ and run this setup again."
}
Write-Host "      Node.js $NodeMajor"
$Npm = "npm"
if ($IsWin) { $Npm = "npm.cmd" }   # npm.ps1 is blocked by the default execution policy; npm.cmd is not
if (-not (Get-Command $Npm -ErrorAction SilentlyContinue)) { Fail "npm was not found although Node.js is installed. Reinstall Node.js." }

# ---- 2. Python environment ---------------------------------------------------------------
Write-Step "[2/5] Creating the Python environment (.venv) ..."
$Venv = Combine $Root ".venv"
$Py = Combine $Venv "bin" "python"
if ($IsWin) { $Py = Combine $Venv "Scripts" "python.exe" }
if (-not (Test-Path $Py)) {
    $pythonExe = $Python[0]
    $pythonArgs = @()
    if ($Python.Length -gt 1) { $pythonArgs = $Python[1..($Python.Length - 1)] }
    & $pythonExe @pythonArgs -m venv $Venv
    Assert-ExitCode "Creating the Python environment"
}
if (-not (Test-Path $Py)) { Fail "The Python environment was not created ($Py is missing)." }

Write-Step "[3/5] Installing backend and AI packages (several minutes on the first run) ..."
& $Py -m pip install --upgrade pip
Assert-ExitCode "Upgrading pip"
& $Py -m pip install -r (Combine $Root "backend" "requirements.txt")
Assert-ExitCode "Installing the Python packages"

# ---- 3. configuration ------------------------------------------------------------------------
Write-Step "[4/5] Writing the backend configuration ..."
$EnvFile = Combine $Root "backend" ".env"
if (Test-Path $EnvFile) {
    Write-Host "      backend/.env already exists - left unchanged."
} else {
    $Secret = "$(& $Py -c "import secrets; print(secrets.token_urlsafe(48))")"
    Assert-ExitCode "Generating the signing key"
    if ($Secret.Trim().Length -lt 40) { Fail "Could not generate the signing key." }
    $Lines = @(
        "# Created by deployment/scripts/setup.ps1 - quick start: SQLite database + built-in device simulator.",
        "# Every available setting is explained in backend/.env.example.",
        "ENVIRONMENT=development",
        "DATABASE_URL=sqlite:///./smart_irrigation_dev.db",
        "AUTO_CREATE_TABLES=true",
        ("JWT_SECRET=" + $Secret.Trim()),
        "SIMULATOR_ENABLED=true",
        "MQTT_ENABLED=false"
    )
    Set-Content -Path $EnvFile -Value $Lines -Encoding ascii
    Write-Host "      backend/.env created."
}

# ---- 4. web application --------------------------------------------------------------------
Write-Step "[5/5] Installing and building the web application ..."
Push-Location (Combine $Root "frontend")
try {
    if (-not (Test-Path ".env.local")) { Copy-Item ".env.example" ".env.local" }
    & $Npm install
    Assert-ExitCode "npm install"
    & $Npm run build
    Assert-ExitCode "Building the web application"
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Setup finished." -ForegroundColor Green
if ($IsWin) {
    Write-Host "Start the application by double-clicking start.bat in $Root"
} else {
    Write-Host "Start the application with: pwsh deployment/scripts/start.ps1   (or deployment/scripts/start.sh)"
}
