# Smart Irrigation - publish this folder to your GitHub account.
#
#   Windows:  double-click push_to_github.bat
#             or:  powershell -ExecutionPolicy Bypass -File deployment\scripts\push-to-github.ps1
#
# What it does
#   1. Makes sure Git and the GitHub command-line tool (gh) are installed (winget, after asking).
#   2. Signs you in to GitHub: gh shows a one-time code and opens github.com in your browser.
#      Your password never passes through this script.
#   3. Turns this folder into a Git repository and commits the project. Local secrets
#      (backend\.env, firmware secrets.h, MQTT certificates) are excluded by .gitignore, and
#      the script refuses to continue if one of them would be published anyway.
#   4. Creates the repository on GitHub if it does not exist yet, and pushes.
#
# Run it again whenever you want to publish later changes.
#
#   -Owner / -Repo     target repository (default abhi-gupta2005/smart-irrigation-ai)
#   -Private / -Public skip the question about visibility. The one-link installer (install.ps1)
#                      only works for a PUBLIC repository.
#
# Status: the Git part (initialise, commit, secret check, push) was executed with PowerShell 7
# on Linux against a local stand-in for GitHub. Signing in, creating the repository on
# github.com and the winget installations have not been exercised.
param(
    [string]$Owner = "abhi-gupta2005",
    [string]$Repo = "smart-irrigation-ai",
    [switch]$Private,
    [switch]$Public,
    [switch]$Yes
)
$ErrorActionPreference = "Stop"
$IsWin = ($env:OS -eq "Windows_NT")
$Root = (Resolve-Path (Join-Path $PSScriptRoot (Join-Path ".." ".."))).Path
$Description = "Smart irrigation with ML-based water prediction: ESP32 firmware, FastAPI backend, Next.js web app, AI engine"

function Combine { return [System.IO.Path]::Combine([string[]]$args) }
function Write-Step([string]$Text) { Write-Host ""; Write-Host $Text -ForegroundColor Green }
function Fail([string]$Text) { Write-Host ""; Write-Host "ERROR: $Text" -ForegroundColor Red; exit 1 }

# Runs a command quietly and reports whether it succeeded (used for yes/no questions to git and gh).
function Test-Command([scriptblock]$Block) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Block *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $previous
    }
}
# Standard output of a command as one trimmed string - "" when the command prints nothing.
function Get-Output([scriptblock]$Block) {
    $out = & $Block
    if ($null -eq $out) { return "" }
    return (($out | ForEach-Object { "$_" }) -join "`n").Trim()
}
function Update-SessionPath {
    if (-not $IsWin) { return }
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($machine, $user) | Where-Object { $_ }) -join ";"
}
function Add-ToPath([string]$Dir) {
    if ($Dir -and (Test-Path $Dir) -and (($env:Path -split [IO.Path]::PathSeparator) -notcontains $Dir)) {
        $env:Path = $Dir + [IO.Path]::PathSeparator + $env:Path
    }
}
function Install-Tool([string]$Command, [string]$WingetId, [string]$Name, [string]$Url, [string]$KnownDir) {
    if (Get-Command $Command -ErrorAction SilentlyContinue) { return }
    if ($IsWin -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        $install = $true
        if (-not $Yes) {
            $answer = Read-Host "$Name is not installed. Install it now with winget? [Y/n]"
            if ($answer -and $answer.Trim().ToLower().StartsWith("n")) { $install = $false }
        }
        if ($install) {
            Write-Host "Installing $Name - a Windows permission prompt may appear ..."
            & winget install --id $WingetId -e --source winget --accept-package-agreements --accept-source-agreements
            Update-SessionPath
            Add-ToPath $KnownDir
        }
    }
    if (-not (Get-Command $Command -ErrorAction SilentlyContinue)) {
        Fail "$Name is required. Install it from $Url, then run this script again."
    }
}

Write-Host "Smart Irrigation - publish to GitHub" -ForegroundColor Green
Write-Host "Project folder: $Root"

# ---- 1. tools ---------------------------------------------------------------------------
Write-Step "[1/4] Checking Git and the GitHub command-line tool ..."
$gitDir = $null
$ghDir = $null
if ($IsWin -and $env:ProgramFiles) {
    $gitDir = Combine $env:ProgramFiles "Git" "cmd"
    $ghDir = Combine $env:ProgramFiles "GitHub CLI"
    Add-ToPath $gitDir
    Add-ToPath $ghDir
}
Install-Tool "git" "Git.Git" "Git" "https://git-scm.com/download/win" $gitDir
Install-Tool "gh" "GitHub.cli" "GitHub CLI" "https://cli.github.com/" $ghDir

# ---- 2. sign in ----------------------------------------------------------------------------
Write-Step "[2/4] Signing in to GitHub ..."
if (-not (Test-Command { gh auth status --hostname github.com })) {
    Write-Host "A one-time code appears below. Press Enter, paste the code on the GitHub page that opens,"
    Write-Host "and approve 'GitHub CLI'. Sign in as $Owner."
    & gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) { Fail "Signing in to GitHub did not complete." }
}
$Login = Get-Output { gh api user --jq ".login" }
if (-not $Login) { Fail "Could not read your GitHub user name. Run 'gh auth login' and try again." }
Write-Host "Signed in as $Login"
if ($Login.ToLower() -ne $Owner.ToLower()) {
    Write-Host "This project is prepared for the account '$Owner', but you are signed in as '$Login'." -ForegroundColor Yellow
    $answer = "y"
    if (-not $Yes) { $answer = Read-Host "Publish to $Login/$Repo instead? [y/N]" }
    if (-not $answer -or -not $answer.Trim().ToLower().StartsWith("y")) {
        Fail "Stopped. Sign in with the right account ('gh auth logout', then run this again)."
    }
    $Owner = $Login
    Write-Host "Note: the installer link in README.md and install.ps1 still names the original account; edit both." -ForegroundColor Yellow
}
& gh auth setup-git
if ($LASTEXITCODE -ne 0) { Fail "Could not connect Git to your GitHub sign-in ('gh auth setup-git' failed)." }

# ---- 3. local repository ----------------------------------------------------------------------
Write-Step "[3/4] Preparing the local Git repository ..."
Set-Location $Root
$firstCommit = $false
if ((Test-Path (Combine $Root ".git")) -and -not (Test-Command { git rev-parse --git-dir })) {
    # Git refuses to work in a folder that it thinks belongs to another user (typical for
    # external or FAT-formatted drives). Tell Git that this folder is yours, then try again.
    & git config --global --add safe.directory ($Root -replace '\\', '/')
    if (-not (Test-Command { git rev-parse --git-dir })) {
        Fail "Git cannot read the repository in $Root. Open a terminal there and run 'git status' to see why."
    }
}
if (-not (Test-Path (Combine $Root ".git"))) {
    & git init
    if ($LASTEXITCODE -ne 0) { Fail "'git init' failed." }
}
if (-not (Test-Command { git rev-parse --verify HEAD })) {
    $firstCommit = $true
    & git symbolic-ref HEAD refs/heads/main      # name the first branch "main" on every Git version
} else {
    & git branch -M main
}
# Commit identity: keep yours if Git already knows it; otherwise use your GitHub name and
# GitHub's private "noreply" address, so no personal e-mail address is published.
$name = Get-Output { git config user.name }
$email = Get-Output { git config user.email }
if (-not $name) {
    $displayName = Get-Output { gh api user --jq ".name" }
    if (-not $displayName -or $displayName -eq "null") { $displayName = $Login }
    & git config user.name $displayName
}
if (-not $email) {
    $userId = Get-Output { gh api user --jq ".id" }
    if (-not $userId) { Fail "Could not read your GitHub account number, which is needed for the private commit address." }
    & git config user.email "$userId+$Login@users.noreply.github.com"
}

& git add -A
if ($LASTEXITCODE -ne 0) { Fail "'git add' failed." }
# Windows has no "executable" flag. Record it for the shell scripts so that they still run
# directly after someone clones the repository on Linux or macOS.
$shellScripts = @(& git ls-files "*.sh")
if ($shellScripts.Count -gt 0) { & git update-index --chmod=+x @shellScripts }

# Safety net: nothing private may be published, whatever .gitignore says.
$secretPattern = '(^|/)\.env$|(^|/)\.env\.local$|(^|/)secrets\.h$|^mqtt/certs/.+|^mqtt/config/passwd$|\.db$|(^|/)\.venv/|(^|/)node_modules/'
$tracked = @(& git ls-files)
$leaks = @($tracked | Where-Object { $_ -match $secretPattern -and $_ -notmatch 'arduino_stubs/' })
if ($leaks.Count -gt 0) {
    Write-Host "These private or generated files are about to be published:" -ForegroundColor Red
    $leaks | Select-Object -First 20 | ForEach-Object { Write-Host "   $_" }
    Fail "Stopped before committing. Remove them from Git ('git rm --cached <file>') and check .gitignore."
}

# Second safety net: an over-broad .gitignore rule must not silently drop source code.
$ignored = @(& git status --ignored --porcelain | Where-Object { $_ -like "!! *" } | ForEach-Object { $_.Substring(3).Trim('"') })
$dropped = @($ignored | Where-Object {
    $_ -match '^(backend/app/|backend/alembic/|backend/tests/|backend/scripts/|ai_engine/|frontend/src/|firmware/src/|firmware/include/|tests/|deployment/|database/|docs/)' -and
    $_ -notmatch '__pycache__|\.pytest_cache|\.pyc$|^ai_engine/data/crop_images/.+/|^ai_engine/data/field_log\.csv$|secrets\.h$|\.env$'
})
if ($dropped.Count -gt 0) {
    Write-Host "These project files are ignored by a .gitignore rule and would be missing on GitHub:" -ForegroundColor Red
    $dropped | Select-Object -First 20 | ForEach-Object { Write-Host "   $_" }
    Fail "Stopped before committing. Fix the .gitignore rule that hides them."
}

$pending = @(& git status --porcelain)
if ($pending.Count -gt 0) {
    if ($firstCommit) {
        & git commit -q -m "Initial commit: Smart Irrigation with ML-Based Water Prediction" `
            -m "Monorepo: Next.js web application, FastAPI backend, ESP32 firmware, AI engine, PostgreSQL schema, Mosquitto configuration, deployment scripts, documentation and tests." `
            -m "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`nClaude-Session: https://claude.ai/code/session_01ThGoDT3qvoG7x24wprZmAv"
    } else {
        & git commit -q -m ("Update project (" + (Get-Date -Format "yyyy-MM-dd HH:mm") + ")")
    }
    if ($LASTEXITCODE -ne 0) { Fail "'git commit' failed." }
    Write-Host ("Committed. The repository now tracks " + $tracked.Count + " files.")
} else {
    Write-Host "Nothing new to commit."
}

# ---- 4. GitHub repository and push --------------------------------------------------------------
Write-Step "[4/4] Publishing to GitHub ..."
$Slug = "$Owner/$Repo"
$RemoteUrl = "https://github.com/$Slug.git"
if ($env:SMART_IRRIGATION_REMOTE_URL) { $RemoteUrl = $env:SMART_IRRIGATION_REMOTE_URL }    # used by the automated test

if (Test-Command { gh repo view $Slug }) {
    Write-Host "The repository $Slug already exists - pushing to it."
} else {
    $visibility = "--public"
    if ($Private) {
        $visibility = "--private"
    } elseif (-not $Public -and -not $Yes) {
        Write-Host "A PUBLIC repository can be seen by everyone and is required for the one-link installer."
        $answer = Read-Host "Create $Slug as a public repository? [Y/n]"
        if ($answer -and $answer.Trim().ToLower().StartsWith("n")) { $visibility = "--private" }
    }
    & gh repo create $Slug $visibility --description $Description
    if ($LASTEXITCODE -ne 0) { Fail "The repository $Slug could not be created on GitHub." }
}

if (Test-Command { git remote get-url origin }) {
    & git remote set-url origin $RemoteUrl
} else {
    & git remote add origin $RemoteUrl
}
& git push -u origin main
if ($LASTEXITCODE -ne 0) {
    Fail ("The push was rejected. If the GitHub repository already contains other commits, either " +
          "choose another name (-Repo) or combine them first: git pull --rebase origin main")
}

Write-Host ""
Write-Host "Published: https://github.com/$Slug" -ForegroundColor Green
Write-Host ""
Write-Host "One-link installer (works while the repository is public) - paste into PowerShell:"
Write-Host ("   powershell -ExecutionPolicy Bypass -Command `"irm https://raw.githubusercontent.com/$Slug/main/install.ps1 | iex`"")
if ($IsWin -and -not $Yes) { Start-Process "https://github.com/$Slug" }
