# Smart Irrigation - one-link installer.
#
# Open PowerShell (Start menu -> type "PowerShell" -> Enter), paste this ONE line and press Enter:
#
#   powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/abhi-gupta2005/smart-irrigation-ai/main/install.ps1 | iex"
#
# It downloads the project from GitHub into a folder on your computer, installs what is missing
# (Python and Node.js, through the Windows package manager, after asking you), builds the
# application and starts it in your browser. Run the same line again later to update: your
# data, your settings (backend\.env) and the installed packages are kept.
#
# Options - set these BEFORE running the line, for example:   $env:SMART_IRRIGATION_DIR = "D:\SmartIrrigation"
#   SMART_IRRIGATION_DIR        where to install   (default: SMART_IRRIGATION_AI in your user folder)
#   SMART_IRRIGATION_NO_START   1 = install only, do not start the application
#
# The download only works while the GitHub repository is PUBLIC.
#
# Status: the download / unpack / setup / start sequence was executed with PowerShell 7 on Linux
# against a local copy of the archive. It has not been run on Windows, and the winget branch
# (installing Python / Node.js) and the desktop shortcut could not be exercised.

function Install-SmartIrrigation {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"     # the progress bar makes downloads very slow in Windows PowerShell
    $IsWin = ($env:OS -eq "Windows_NT")

    $Owner = "abhi-gupta2005"
    $Repo = "smart-irrigation-ai"
    $Branch = "main"
    $ZipUrl = "https://github.com/$Owner/$Repo/archive/refs/heads/$Branch.zip"
    if ($env:SMART_IRRIGATION_ZIP_URL) { $ZipUrl = $env:SMART_IRRIGATION_ZIP_URL }    # used by the automated test

    $Target = $env:SMART_IRRIGATION_DIR
    if (-not $Target) { $Target = Join-Path $HOME "SMART_IRRIGATION_AI" }

    Write-Host ""
    Write-Host "Smart Irrigation with ML-Based Water Prediction - installer" -ForegroundColor Green
    Write-Host "Source:  https://github.com/$Owner/$Repo"
    Write-Host "Folder:  $Target"

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch { }

    # Updating an installation that is running: files in use cannot be replaced reliably.
    $running = $false
    try {
        $running = ((Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200)
    } catch { }
    if ($running) {
        Write-Host ""
        Write-Host "The application is running at the moment. Close its two server windows now if you can;" -ForegroundColor Yellow
        Write-Host "if this update stops with an error, close them and run the installer line again." -ForegroundColor Yellow
    }

    $Temp = Join-Path ([System.IO.Path]::GetTempPath()) ("smart-irrigation-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $Temp | Out-Null
    try {
        Write-Host ""
        Write-Host "[1/3] Downloading the project ..." -ForegroundColor Green
        $Zip = Join-Path $Temp "project.zip"
        try {
            Invoke-WebRequest -Uri $ZipUrl -OutFile $Zip -UseBasicParsing
        } catch {
            throw ("The project could not be downloaded from $ZipUrl ($($_.Exception.Message)). " +
                   "Check the internet connection, and that the GitHub repository exists and is public.")
        }
        $Unpacked = Join-Path $Temp "unpacked"
        Expand-Archive -Path $Zip -DestinationPath $Unpacked -Force
        # A GitHub archive contains one top-level folder (<repository>-<branch>).
        $Source = Get-ChildItem -LiteralPath $Unpacked -Directory -Force | Select-Object -First 1
        if (-not $Source -or -not (Test-Path (Join-Path $Source.FullName "README.md"))) {
            throw "The downloaded archive does not look like the Smart Irrigation project."
        }
        New-Item -ItemType Directory -Force -Path $Target | Out-Null
        Get-ChildItem -LiteralPath $Source.FullName -Force | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination $Target -Recurse -Force
        }
    } finally {
        Remove-Item -LiteralPath $Temp -Recurse -Force -ErrorAction SilentlyContinue
    }

    $PsExe = (Get-Process -Id $PID).Path
    $Scripts = [System.IO.Path]::Combine($Target, "deployment", "scripts")

    Write-Host ""
    Write-Host "[2/3] Setting up (this takes several minutes the first time) ..." -ForegroundColor Green
    & $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Scripts "setup.ps1")
    if ($LASTEXITCODE -ne 0) { throw "Setup did not finish. The messages above say why; fix that and run the installer line again." }

    if ($IsWin) {
        try {
            $shell = New-Object -ComObject WScript.Shell
            $shortcut = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Smart Irrigation.lnk"))
            $shortcut.TargetPath = Join-Path $Target "start.bat"
            $shortcut.WorkingDirectory = $Target
            $shortcut.Description = "Start the Smart Irrigation platform"
            $shortcut.Save()
            Write-Host "A 'Smart Irrigation' shortcut was added to the desktop."
        } catch {
            Write-Host "(The desktop shortcut could not be created; use start.bat in $Target instead.)"
        }
    }

    Write-Host ""
    if ($env:SMART_IRRIGATION_NO_START -eq "1") {
        Write-Host "[3/3] Installed. Start it with start.bat in $Target" -ForegroundColor Green
        return
    }
    # Setup may just have installed Python or Node.js; this window's PATH does not know them yet.
    # (start.ps1 refreshes it as well - this keeps the window usable for you afterwards.)
    if ($IsWin) {
        $entries = @($env:Path -split ";" | Where-Object { $_ })
        $registered = @([Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User")) -join ";"
        foreach ($entry in ($registered -split ";")) {
            if ($entry -and ($entries -notcontains $entry)) { $entries += $entry }
        }
        $env:Path = $entries -join ";"
    }
    Write-Host "[3/3] Starting the application ..." -ForegroundColor Green
    & $PsExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Scripts "start.ps1")
    if ($LASTEXITCODE -ne 0) { throw "The application did not start. Look at the two server windows for the error." }
    Write-Host ""
    Write-Host "Done. The application is open at http://localhost:3000" -ForegroundColor Green
    Write-Host "Next time, start it with the desktop shortcut or with start.bat in $Target"
}

try {
    Install-SmartIrrigation
} catch {
    Write-Host ""
    Write-Host ("Installation failed: " + $_.Exception.Message) -ForegroundColor Red
}
