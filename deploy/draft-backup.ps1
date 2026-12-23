<#
.SYNOPSIS
Runs the OnTheClock server on this PC as the backup for draft night (docs/DRAFT_DAY.md).

.DESCRIPTION
-Action Check (the default; run it a day or more before a draft): finds the backend's
Python and the newest trained models the server accepts, starts the server on a free
port, waits for /healthz to say "models": "present", makes it read Sleeper's season
projections once so that a copy is kept in data\draft-backup\kept, stops it, and prints
"Ready", or the one thing to fix. It gives up after -TimeoutSeconds (90).

-Action Start: runs the server on 127.0.0.1:8000 (or -Port), prints the three steps for
the extension, and stays open. Closing the window, or Ctrl+C, stops it.

The server listens on 127.0.0.1 only, so nothing outside this PC can reach it. It runs
without an accounts file, an access key or any secret, and its saved Sleeper data is
only what Sleeper publishes. Settings it runs with:

    ONTHECLOCK_ADVICE_PROJECTIONS=sleeper
    ONTHECLOCK_MODELS_DIR=<newest data\models-* the server accepts, or -Models>
    ONTHECLOCK_KEPT_DIR=<repo>\data\draft-backup\kept
    ONTHECLOCK_DEPLOYED_COMMIT=<this clone's commit>  (makes the server load its models at
                                                       the start, so broken ones show)

Any other ONTHECLOCK_* variable set in the window is left out of the server's settings.

-Action Settings prints those settings and the command line as JSON and starts nothing
(the tests start the real server with exactly these).

.EXAMPLE
.\deploy\draft-backup.ps1                 # the day before: is this PC ready?
.\deploy\draft-backup.ps1 -Action Start   # draft night: run the server
.\deploy\draft-backup.ps1 -Action Start -Port 8001
#>
[CmdletBinding()]
param(
    [ValidateSet("Check", "Start", "Settings")]
    [string]$Action = "Check",
    # 0: Start uses 8000 and Check any free port.
    [ValidateRange(0, 65535)]
    [int]$Port = 0,
    [string]$Models = "",
    [string]$RepoRoot = "",
    [ValidateRange(5, 600)]
    [int]$TimeoutSeconds = 90,
    # Tests point the server at a stand-in for Sleeper (the address without /v1).
    [string]$SleeperUrl = "",
    # Tests set the day (yyyy-MM-dd) the season being drafted is worked out from.
    [string]$Today = ""
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
# Set here, not as parameter defaults: Windows PowerShell 5.1 started with -File leaves
# $PSScriptRoot empty while it works out the defaults.
if (-not $RepoRoot) { $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path }
$RepoRoot = $RepoRoot.TrimEnd("\", "/")

$onWindows = -not ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows)
$backupDir = Join-Path $RepoRoot "data\draft-backup"
$keptDir = Join-Path $backupDir "kept"
$todayDate = if ($Today) { [datetime]::ParseExact($Today, "yyyy-MM-dd", [Globalization.CultureInfo]::InvariantCulture) } else { Get-Date }
# As the server works it out (draft_season): drafts are in late summer, so from October on
# the next one is next year's.
$draftSeason = if ($todayDate.Month -ge 10) { $todayDate.Year + 1 } else { $todayDate.Year }
$ModelFiles = @("archetypes.json", "adp.json")   # what the server reads (main.py MODEL_FILES)

function Stop-Here([string]$Text) {
    # The one thing to fix, then a non-zero exit (a script run with -File exits with it).
    # Write-Host, not Write-Output: this is also called inside functions whose output is
    # collected.
    Write-Host ""
    Write-Host "NOT READY: $Text"
    exit 1
}

function Find-Python {
    foreach ($relative in @("backend\.venv\Scripts\python.exe", "backend/.venv/bin/python")) {
        $candidate = Join-Path $RepoRoot $relative
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    return ""
}

function Test-ModelFolder([string]$Folder) {
    foreach ($name in $ModelFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $Folder $name) -PathType Leaf)) { return $false }
    }
    return $true
}

function Find-ModelFolders {
    # With -Models, that folder alone; else every data\models-* with the files, newest first.
    if ($Models) {
        if (-not (Test-Path -LiteralPath $Models -PathType Container)) {
            Stop-Here "the models folder $Models does not exist."
        }
        $folder = (Resolve-Path -LiteralPath $Models).Path
        if (-not (Test-ModelFolder $folder)) {
            Stop-Here "$folder has no $($ModelFiles -join ' and '). Pick a trained models folder with -Models."
        }
        return $folder
    }
    $found = @()
    $data = Join-Path $RepoRoot "data"
    if (Test-Path -LiteralPath $data -PathType Container) {
        $found = @(Get-ChildItem -LiteralPath $data -Directory -Filter "models-*" |
            Where-Object { Test-ModelFolder $_.FullName } |
            Sort-Object LastWriteTime -Descending |
            ForEach-Object { $_.FullName })
    }
    return $found
}

function Get-CommitId {
    # Any hex commit id makes the server read its models at the start, so /healthz says
    # "unreadable" for a folder it can't load (without one it says "present" when the
    # files merely exist). The id is shown in /healthz and used for nothing else.
    $id = ""
    try {
        $ErrorActionPreference = "Continue"
        $found = (& git -C $RepoRoot rev-parse HEAD 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $found -match '^[0-9a-f]{7,64}$') { $id = $found }
    } catch { Write-Verbose "no git: $($_.Exception.Message)" }
    if (-not $id) { $id = "0000000000000000" }
    return $id
}

function Get-ServerSettings([string]$ModelsDir) {
    $settings = [ordered]@{
        ONTHECLOCK_ADVICE_PROJECTIONS = "sleeper"
        ONTHECLOCK_MODELS_DIR         = $ModelsDir
        ONTHECLOCK_KEPT_DIR           = $keptDir
        ONTHECLOCK_DEPLOYED_COMMIT    = Get-CommitId
    }
    if ($SleeperUrl) {
        $settings["ONTHECLOCK_SLEEPER_BASE_URL"] = "$SleeperUrl/v1"
        $settings["ONTHECLOCK_SLEEPER_PROJECTIONS_URL"] = $SleeperUrl
    }
    return $settings
}

function Get-ServerArguments([int]$ListenPort) {
    return @("-m", "uvicorn", "ontheclock.main:app", "--host", "127.0.0.1", "--port", "$ListenPort",
        "--no-access-log", "--log-level", "warning", "--ws-max-size", "4096")
}

function Test-PortFree([int]$Number) {
    $listener = $null
    try {
        $listener = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Loopback), $Number
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        if ($listener) { $listener.Stop() }
    }
}

function Get-FreePort {
    $listener = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Loopback), 0
    $listener.Start()
    try { return ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port } finally { $listener.Stop() }
}

function Get-PortOwner([int]$Number) {
    # "name (id)" of what listens there, or "another program" when it can't be found.
    try {
        $connection = Get-NetTCPConnection -LocalPort $Number -State Listen -ErrorAction Stop | Select-Object -First 1
        $process = Get-Process -Id $connection.OwningProcess -ErrorAction Stop
        return "$($process.ProcessName) (process $($process.Id))"
    } catch {
        return "another program"
    }
}

function Stop-ProcessTree($Process) {
    if (-not $Process) { return }
    try {
        if (-not $onWindows) {
            & pkill -KILL -P $Process.Id 2>$null
            $Process.Kill()
        } else {
            # /T: the server's own helper processes too.
            & taskkill.exe /PID $Process.Id /T /F 2>&1 | Out-Null
        }
        $null = $Process.WaitForExit(10000)
    } catch {
        Write-Verbose "stopping the server: $($_.Exception.Message)"
    }
}

function Read-Health([int]$ListenPort) {
    try {
        return Invoke-RestMethod -Uri "http://127.0.0.1:$ListenPort/healthz" -TimeoutSec 2 -ErrorAction Stop
    } catch {
        return $null
    }
}

function Wait-Healthy($Process, [int]$ListenPort, [datetime]$Deadline) {
    # The /healthz answer once the server gives one; $null if it stopped or time ran out.
    while ([datetime]::UtcNow -lt $Deadline) {
        if ($Process.HasExited) { return $null }
        $health = Read-Health $ListenPort
        if ($health) { return $health }
        Start-Sleep -Milliseconds 300
    }
    return $null
}

function Use-ServerEnvironment([hashtable]$Settings) {
    # Takes every ONTHECLOCK_* variable out of this window's environment and sets the
    # backup's; returns what was there, for Restore-Environment.
    $saved = @{}
    foreach ($item in @(Get-ChildItem Env: | Where-Object { $_.Name -like "ONTHECLOCK_*" })) {
        $saved[$item.Name] = $item.Value
        Remove-Item -LiteralPath "Env:$($item.Name)"
    }
    foreach ($name in $Settings.Keys) { Set-Item -LiteralPath "Env:$name" -Value $Settings[$name] }
    return $saved
}

function Restore-Environment([hashtable]$Saved, [hashtable]$Settings) {
    foreach ($name in $Settings.Keys) { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
    foreach ($name in $Saved.Keys) { Set-Item -LiteralPath "Env:$name" -Value $Saved[$name] }
}

function Get-ModelsState($Health) {
    # "present", "unreadable", "missing", or "unknown" for an answer that has no such field
    # (something else answering on the port).
    if ($Health -and ($Health.PSObject.Properties.Name -contains "models")) { return "$($Health.models)" }
    return "unknown"
}

function Get-KeptSeasons {
    if (-not (Test-Path -LiteralPath $keptDir -PathType Container)) { return @() }
    return @(Get-ChildItem -LiteralPath $keptDir -Filter "projections-*.json.gz" -File)
}

function Show-LogTail([string]$LogFile) {
    if (-not (Test-Path -LiteralPath $LogFile)) { return }
    $lines = @(Get-Content -LiteralPath $LogFile -Tail 8 -ErrorAction SilentlyContinue)
    if ($lines.Count) { Write-Output "The server said:"; $lines | ForEach-Object { Write-Output "  $_" } }
}

# ------------------------------------------------------------------ the actions

$python = Find-Python
if (-not $python) {
    Stop-Here "the backend is not set up on this PC. Run deploy\home-setup.ps1 once (it installs it), then try again."
}
$candidates = @(Find-ModelFolders)
if ($candidates.Count -eq 0) {
    Stop-Here "no trained models found (a data\models-* folder with $($ModelFiles -join ' and ')). Without them there are no pick odds; copy a models folder here, or pass -Models."
}

if ($Action -eq "Settings") {
    $listen = if ($Port) { $Port } else { 8000 }
    [ordered]@{
        python    = $python
        workDir   = $backupDir
        env       = Get-ServerSettings $candidates[0]
        arguments = @(Get-ServerArguments $listen)
    } | ConvertTo-Json -Depth 4
    exit 0
}

New-Item -ItemType Directory -Force -Path $keptDir | Out-Null

function Start-Backup([string]$Folder, [int]$ListenPort, [bool]$Hidden, [datetime]$Deadline) {
    # Starts the server on $Folder's models and waits for /healthz. Returns the process,
    # what /healthz said, and what to give Restore-Environment. The caller stops it.
    $settings = Get-ServerSettings $Folder
    $saved = Use-ServerEnvironment $settings
    $process = $null
    $health = $null
    try {
        if ($Hidden) {
            # No window of its own (a hidden one; PowerShell on Linux has no such thing).
            $style = @{}
            if ($onWindows) { $style["WindowStyle"] = "Hidden" }
            $process = Start-Process -FilePath $python -ArgumentList (Get-ServerArguments $ListenPort) `
                -WorkingDirectory $backupDir -PassThru @style `
                -RedirectStandardOutput (Join-Path $backupDir "check.log") -RedirectStandardError (Join-Path $backupDir "check-error.log")
        } else {
            # No new window and no redirect: the server shares this one, so closing it (or
            # Ctrl+C) stops the server too.
            $process = Start-Process -FilePath $python -ArgumentList (Get-ServerArguments $ListenPort) `
                -WorkingDirectory $backupDir -NoNewWindow -PassThru
        }
        $health = Wait-Healthy $process $ListenPort $Deadline
    } catch {
        Stop-ProcessTree $process
        Restore-Environment $saved $settings
        throw
    }
    return [pscustomobject]@{ Process = $process; Health = $health; Saved = $saved; Settings = $settings }
}

function Stop-Backup($Run) {
    if (-not $Run) { return }
    Stop-ProcessTree $Run.Process
    Restore-Environment $Run.Saved $Run.Settings
}

function Format-Day($File) { return $File.LastWriteTime.ToString("d MMM yyyy") }

if ($Action -eq "Check") {
    $deadline = [datetime]::UtcNow.AddSeconds($TimeoutSeconds)
    $listen = if ($Port) { $Port } else { Get-FreePort }
    if (-not (Test-PortFree $listen)) {
        Stop-Here "port $listen is used by $(Get-PortOwner $listen). Free it or pass -Port."
    }
    $chosen = ""
    $lastLog = Join-Path $backupDir "check-error.log"
    $fresh = $null
    foreach ($folder in $candidates) {
        if ([datetime]::UtcNow -ge $deadline) { break }
        $run = $null
        try {
            # Taken before the server starts: it reads at its start too, and a copy written
            # during a slow start is still new.
            $began = [datetime]::UtcNow.AddSeconds(-2)
            $run = Start-Backup $folder $listen $true $deadline
            $state = Get-ModelsState $run.Health
            if ($state -eq "present") {
                $chosen = $folder
                # Ask for the page that makes the server read Sleeper's projections once. A
                # copy of the season being drafted written since the start is a new one;
                # an old one, or another season's (the server reads again whatever it has
                # kept), proves nothing about this draft.
                try { Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$listen/api/v1/dynasty/trade-values" -TimeoutSec 30 | Out-Null } catch { Write-Verbose "projections read: $($_.Exception.Message)" }
                # The read is over when that answer came (a failed one answers at once); the
                # copy is written a moment later.
                $wait = [datetime]::UtcNow.AddSeconds(15)
                if ($wait -gt $deadline) { $wait = $deadline }
                while ([datetime]::UtcNow -lt $wait -and -not $fresh -and -not $run.Process.HasExited) {
                    $fresh = @(Get-KeptSeasons | Where-Object { $_.Name -eq "projections-$draftSeason.json.gz" -and $_.LastWriteTimeUtc -ge $began }) | Sort-Object LastWriteTime -Descending | Select-Object -First 1
                    if (-not $fresh) { Start-Sleep -Milliseconds 500 }
                }
                break
            }
        } finally {
            Stop-Backup $run
        }
        $note = if ($run.Health) { "its models showed as '$state'" } else { "it did not answer in time" }
        Write-Output "The server did not accept $folder ($note)."
    }
    if (-not $chosen) {
        Show-LogTail $lastLog
        Stop-Here "no models folder worked (see above). Retrain or copy a good data\models-* folder."
    }
    if (-not $fresh) {
        Show-LogTail $lastLog
        $why = "Sleeper's projections were not read just now: check the internet connection, or Sleeper has not published projections for the coming season yet (usually until spring or summer)."
        $old = @(Get-KeptSeasons | Where-Object { $_.Name -eq "projections-$draftSeason.json.gz" }) | Select-Object -First 1
        if ($old) {
            Write-Output ""
            Write-Output "Ready with an OLD copy of Sleeper's projections: $($old.Name), saved $(Format-Day $old)."
            Write-Output "  $why"
            Write-Output "  Models: $chosen"
            Write-Output "  Run this again closer to the draft."
            exit 0
        }
        $last = @(Get-KeptSeasons) | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $lastNote = if ($last) { " The newest saved copy is $($last.Name) (saved $(Format-Day $last)), not for the $draftSeason draft." } else { "" }
        Stop-Here "no saved copy of Sleeper's projections for the $draftSeason draft. $why$lastNote Without one there is no advice if Sleeper is down on the night."
    }
    Write-Output ""
    Write-Output "Ready. Models: $chosen"
    Write-Output "Saved Sleeper projections: $($fresh.Name) ($($fresh.LastWriteTime.ToString('yyyy-MM-dd HH:mm')))"
    Write-Output "On draft night: .\deploy\draft-backup.ps1 -Action Start"
    exit 0
}

# Start
$listen = if ($Port) { $Port } else { 8000 }
if (-not (Test-PortFree $listen)) {
    Stop-Here "port $listen is used by $(Get-PortOwner $listen). Close it, or run again with -Port <another number> (and use that number below)."
}
$run = $null
try {
    # The same choice Check makes: the newest models folder the server accepts. Only when
    # none works is the newest started anyway, with a warning.
    $good = $null
    foreach ($folder in $candidates) {
        $run = Start-Backup $folder $listen $false ([datetime]::UtcNow.AddSeconds(60))
        if ((Get-ModelsState $run.Health) -eq "present") { $good = $run; break }
        $why = if ($run.Health) { "its models showed as '$(Get-ModelsState $run.Health)'" } else { "it did not answer" }
        Write-Output "The server did not accept $folder ($why)."
        Stop-Backup $run
        $run = $null
        if (-not (Test-PortFree $listen)) { Start-Sleep -Seconds 1 }
    }
    if (-not $good) {
        $run = Start-Backup $candidates[0] $listen $false ([datetime]::UtcNow.AddSeconds(60))
        if (-not $run.Health) {
            Stop-Here "the server did not start (its message is above)."
        }
    }
    $url = "http://127.0.0.1:$listen"
    Write-Output ""
    if (-not $good) {
        Write-Output "WARNING: no models folder worked ('$(Get-ModelsState $run.Health)' for $($candidates[0])): there will be no pick odds."
    }
    if (@(Get-KeptSeasons).Count -eq 0) {
        Write-Output "NOTE: no saved copy of Sleeper's projections. If Sleeper is down there will be no advice."
    }
    Write-Output "RUNNING at $url  (keep this window open; closing it stops the server)"
    Write-Output ""
    Write-Output "  1. Extension > Settings > 'Another server, or an access key': Server address = $url"
    Write-Output "     Leave Access key empty. Save."
    Write-Output "  2. Reload the draft tab (F5). The panel fills in within seconds."
    Write-Output "  3. After the draft: clear the Server address box, Save, and sign in again."
    Write-Output ""
    Write-Output "The phone page and anything tied to your account do not work on this server."
    $run.Process.WaitForExit()
    Write-Output "The server stopped (exit code $($run.Process.ExitCode))."
    exit 1
} finally {
    Stop-Backup $run
}
