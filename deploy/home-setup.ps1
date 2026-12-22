<#
.SYNOPSIS
One command that brings this PC up to date after time away. Safe to run again.

.DESCRIPTION
In this order, checking each step:

  1. updates this clone to the latest main (fast-forward only: nothing of yours is lost);
  2. updates the backend's packages in backend\.venv;
  3. registers the PC tasks (deploy\setup-pc.ps1) and the daily news task
     (deploy\news-task.ps1);
  4. makes sure the browser extension Chrome loads is built from the latest code;
  5. queues the waiting training jobs (deploy\pc-jobs);
  6. sets the two Railway keys of docs\DEPLOY.md step 5 if they are not set yet (it asks
     first, never replaces one, and never prints or keeps a key);
  7. checks that the scheduled tasks exist, then lists what only you can do.

A step that fails is reported and the steps that don't depend on it still run. Every
program it starts has a time limit. Exit code 0: every step worked; 1: something failed.

.EXAMPLE
git checkout main; git pull --ff-only; powershell -ExecutionPolicy Bypass -File .\deploy\home-setup.ps1
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "",
    [ValidateSet("Ask", "Set", "Skip")]
    [string]$RailwayKeys = "Ask",
    [string]$Service = "OnTheClock",
    # Set by the script itself after an update brought a newer version of it.
    [switch]$SkipPull,
    # The rest is for the tests, which run this against stand-ins.
    [string]$ScriptDir = "",
    [string]$Git = "",
    [string]$Ontheclock = "",
    [string]$VenvPython = "",
    [string]$Uv = "",
    [string]$Npm = "",
    [string]$Railway = "",
    # A script that prints "yes" when the scheduled task it is given exists.
    [string]$TaskProbe = "",
    [ValidateRange(1, 3600)]
    [int]$TimeLimitSeconds = 1800
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

# Set here, not as parameter defaults: Windows PowerShell 5.1 started with -File leaves
# $PSScriptRoot empty while it works out the defaults.
if (-not $ScriptDir) { $ScriptDir = $PSScriptRoot }
if (-not $RepoRoot) { $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path }

$RepoRoot = $RepoRoot.TrimEnd("\", "/")
$onWindows = $PSVersionTable.PSEdition -ne "Core" -or $IsWindows
$backend = Join-Path $RepoRoot "backend"
$data = Join-Path $RepoRoot "data"
$clients = Join-Path $RepoRoot "clients"
if (-not $Ontheclock) { $Ontheclock = Join-Path $backend ".venv\Scripts\ontheclock.exe" }
if (-not $VenvPython) { $VenvPython = Join-Path $backend ".venv\Scripts\python.exe" }
$taskNames = @(
    "OnTheClock job runner", "OnTheClock model promote", "OnTheClock captures copy",
    "OnTheClock Sleeper snapshot", "OnTheClock news evidence")

$results = New-Object System.Collections.Generic.List[object]
$todo = New-Object System.Collections.Generic.List[string]
$state = @{ Queued = 0; KeysReady = $false }

# ------------------------------------------------------------------ helpers

function Find-Tool([string]$Given, [string[]]$Names, [string[]]$Places) {
    if ($Given) { return $Given }
    foreach ($name in $Names) {
        $found = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) { return $found.Source }
    }
    foreach ($place in $Places) { if ($place -and (Test-Path -LiteralPath $place)) { return $place } }
    return ""
}

function Join-IfSet([string]$Base, [string]$Child) {
    if ($Base) { return (Join-Path $Base $Child) }
    return ""
}

function Invoke-Bounded {
    # Runs a program with a time limit and no keyboard input, so nothing can sit waiting.
    # -Capture returns what it printed instead of showing it; -InputText goes to stdin.
    param(
        [string]$Program, [string[]]$Arguments = @(), [string]$WorkDir = $RepoRoot,
        [int]$Seconds = $TimeLimitSeconds, [switch]$Capture, [string]$InputText = ""
    )
    $words = @($Arguments)
    if ($Program -like "*.ps1") {
        $words = @("-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", $Program) + $words
        $Program = (Get-Process -Id $PID).Path
    }
    $line = (@($words | ForEach-Object { '"' + $_.TrimEnd("\") + '"' }) -join " ")
    $start = New-Object Diagnostics.ProcessStartInfo
    if ($Program -like "*.cmd" -or $Program -like "*.bat") {
        $start.FileName = Join-Path $env:SystemRoot "System32\cmd.exe"
        $start.Arguments = '/d /s /c ""' + $Program + '" ' + $line + '"'
    } else {
        $start.FileName = $Program
        $start.Arguments = $line
    }
    $start.WorkingDirectory = $WorkDir
    $start.UseShellExecute = $false
    $start.RedirectStandardInput = $true
    if ($Capture) {
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
    }
    # Windows PowerShell would otherwise put a byte-order mark before what goes to stdin.
    try { [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false } catch { Write-Verbose "no console" }
    $process = [Diagnostics.Process]::Start($start)
    $out = $null
    $err = $null
    if ($Capture) {
        $out = $process.StandardOutput.ReadToEndAsync()
        $err = $process.StandardError.ReadToEndAsync()
    }
    if ($InputText) {
        $bytes = [Text.Encoding]::ASCII.GetBytes($InputText)
        $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $process.StandardInput.BaseStream.Flush()
    }
    $process.StandardInput.Close()
    if (-not $process.WaitForExit($Seconds * 1000)) {
        if ($onWindows) { & taskkill.exe /T /F /PID $process.Id | Out-Null } else { $process.Kill($true) }
        [void]$process.WaitForExit(10000)
        Write-Host "Stopped after $Seconds seconds: $(Split-Path $Program -Leaf)"
        return @{ Code = 124; Out = ""; Err = "" }
    }
    $result = @{ Code = $process.ExitCode; Out = ""; Err = "" }
    if ($Capture) {
        if ($out.Wait(10000)) { $result.Out = $out.Result }
        if ($err.Wait(10000)) { $result.Err = $err.Result }
    }
    return $result
}

function Invoke-Checked {
    param([string]$What, [string]$Program, [string[]]$Arguments = @(), [string]$WorkDir = $RepoRoot)
    $run = Invoke-Bounded $Program $Arguments -WorkDir $WorkDir
    if ($run.Code -ne 0) { throw "$What failed (exit code $($run.Code))" }
}

function Get-GitText([string[]]$Arguments) {
    $run = Invoke-Bounded $gitExe (@("-C", $RepoRoot) + $Arguments) -Capture -Seconds ([Math]::Min(300, $TimeLimitSeconds))
    if ($run.Code -ne 0) { throw "git $($Arguments[0]) failed: $($run.Err.Trim())" }
    return $run.Out.Trim()
}

function Test-Task([string]$Name) {
    if ($TaskProbe) {
        return ((Invoke-Bounded $TaskProbe @("-Name", $Name) -Capture).Out.Trim() -eq "yes")
    }
    return [bool](Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue)
}

function Invoke-Step([string]$Name, [scriptblock]$Body) {
    Write-Host ""
    Write-Host "== $Name =="
    try {
        $note = "$(& $Body)"
        $status = "ok"
        if ($note -like "skipped:*") { $status = "skipped"; $note = $note.Substring(8).Trim() }
    } catch {
        $status = "FAILED"
        $note = $_.Exception.Message
    }
    Write-Host "$status  $note"
    $results.Add(@{ Name = $Name; Status = $status; Note = $note })
}

function Write-Summary {
    Write-Host ""
    Write-Host "================ Summary ================"
    foreach ($r in $results) { Write-Host ("{0,-8} {1}: {2}" -f $r.Status, $r.Name, $r.Note) }
    $failed = @($results | Where-Object { $_.Status -eq "FAILED" })
    if ($failed.Count -gt 0) {
        Write-Host ""
        Write-Host "$($failed.Count) step(s) FAILED. Paste this output into the project chat, or fix and run it again."
    }
    if ($todo.Count -gt 0) {
        Write-Host ""
        Write-Host "Only you can do these, in this order:"
        $n = 1
        foreach ($item in $todo) { Write-Host "  $n. $item"; $n++ }
    }
    if ($failed.Count -gt 0) { return 1 }
    return 0
}

# ------------------------------------------------------------------ 1. the code

$programFiles = $env:ProgramFiles
$vsGit = ""
$vswhere = Join-IfSet ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
if (-not $Git -and $vswhere -and (Test-Path -LiteralPath $vswhere)) {
    $vs = & $vswhere -latest -property installationPath
    $vsGit = Join-IfSet "$vs" "Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd\git.exe"
}
$gitExe = Find-Tool $Git @("git") @((Join-IfSet $programFiles "Git\cmd\git.exe"), $vsGit)

if (-not $SkipPull) {
    $before = (Get-FileHash -LiteralPath $PSCommandPath).Hash
    Invoke-Step "Latest code" {
        if (-not $gitExe) { throw "git was not found; install Git for Windows" }
        Invoke-Checked "git fetch" $gitExe @("-C", $RepoRoot, "fetch", "--quiet", "origin", "main")
        $branch = Get-GitText @("rev-parse", "--abbrev-ref", "HEAD")
        if ($branch -ne "main") {
            # Refuses, changing nothing, if uncommitted edits are in the way. The branch stays.
            Invoke-Checked "switching from '$branch' to main (commit or stash your edits first)" $gitExe @("-C", $RepoRoot, "checkout", "--quiet", "main")
        }
        Invoke-Checked "updating main (it has commits or edits of its own; nothing was overwritten)" $gitExe @("-C", $RepoRoot, "merge", "--ff-only", "--quiet", "origin/main")
        $at = Get-GitText @("log", "-1", "--format=%h %s")
        if ($branch -ne "main") { "main at $at (you were on '$branch'; it is still there)" } else { "main at $at" }
    }
    if ($results[0].Status -ne "ok") {
        $todo.Add("Nothing else was run, so that old code is never set up. Fix the line above and run the command again.")
        exit (Write-Summary)
    }
    if ((Get-FileHash -LiteralPath $PSCommandPath).Hash -ne $before) {
        Write-Host "This script was updated; starting the new one."
        & $PSCommandPath @PSBoundParameters -SkipPull
        exit $LASTEXITCODE
    }
}

# ------------------------------------------------------------------ 2. backend

Invoke-Step "Backend packages" {
    if (-not (Test-Path -LiteralPath $Ontheclock)) {
        throw "$Ontheclock is missing: run 'uv sync' in the backend folder (backend\README.md)"
    }
    $uvExe = Find-Tool $Uv @("uv") @((Join-IfSet $HOME ".local\bin\uv.exe"), (Join-IfSet $HOME ".cargo\bin\uv.exe"))
    $how = "checked"
    if ($uvExe) {
        Invoke-Checked "uv sync" $uvExe @("sync", "--frozen") -WorkDir $backend
        $how = "updated with uv"
    } elseif ((Invoke-Bounded $VenvPython @("-I", "-m", "pip", "--version") -Capture).Code -eq 0) {
        $lock = Invoke-Bounded $VenvPython @("-I", (Join-Path $ScriptDir "lock-constraints.py"), (Join-Path $backend "uv.lock")) -Capture
        if ($lock.Code -ne 0 -or -not $lock.Out.Trim()) { throw "could not read backend\uv.lock" }
        $pins = Join-Path $backend ".venv\constraints.txt"
        Set-Content -LiteralPath $pins -Value $lock.Out -Encoding ASCII
        Invoke-Checked "pip install" $VenvPython @("-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-input", "-c", $pins, "-e", $backend)
        $how = "updated with pip"
    }
    $probe = Invoke-Bounded $Ontheclock @("news", "collect", "--help") -Capture
    if ($probe.Code -ne 0) { throw "ontheclock does not start: $($probe.Err.Trim())" }
    "$how; ontheclock starts"
}

# ------------------------------------------------------------------ 3. tasks

Invoke-Step "PC tasks" {
    New-Item -ItemType Directory -Force -Path $data | Out-Null
    $common = @("-Action", "Register", "-RepoRoot", $RepoRoot)
    $busy = (Invoke-Bounded $Ontheclock @("jobs", "status", "--data", $data) -Capture).Code -eq 3
    if ($busy -and (Test-Task $taskNames[0])) {
        # Registering the job runner again would update its code under a running job.
        foreach ($file in "model-promote-task.ps1", "captures-task.ps1", "snapshot-task.ps1") {
            Invoke-Checked $file (Join-Path $ScriptDir $file) $common
        }
        "registered; the job runner is busy with a job and was left as it is"
    } else {
        Invoke-Checked "setup-pc.ps1" (Join-Path $ScriptDir "setup-pc.ps1") $common
        "job runner, model promote, captures copy and Sleeper snapshot registered"
    }
}

Invoke-Step "Daily news task" {
    Invoke-Checked "news-task.ps1" (Join-Path $ScriptDir "news-task.ps1") @("-Action", "Register", "-RepoRoot", $RepoRoot)
    "registered"
}

# ------------------------------------------------------------------ 4. extension

Invoke-Step "Browser extension" {
    $built = Join-Path $clients "dist\extension\manifest.json"
    $stamp = Join-Path $clients "dist\ontheclock-build.txt"
    $tree = Get-GitText @("rev-parse", "HEAD:clients")
    # The job runner task builds it too: share its lock so two builds never overlap.
    New-Item -ItemType Directory -Force -Path (Join-Path $clients "dist") | Out-Null
    $lock = $null
    $deadline = (Get-Date).AddSeconds([Math]::Min(600, $TimeLimitSeconds))
    while ($null -eq $lock) {
        try {
            $lock = [IO.File]::Open((Join-Path $clients "dist\ontheclock-build.lock"), "OpenOrCreate", "ReadWrite", "None")
        } catch {
            if ((Get-Date) -gt $deadline) { throw "another extension build has not finished; run this again later" }
            Start-Sleep -Seconds 2
        }
    }
    try {
        if ((Test-Path -LiteralPath $built) -and (Test-Path -LiteralPath $stamp) -and ((Get-Content -Raw -LiteralPath $stamp).Trim() -eq $tree)) {
            "already built from the latest code"
        } elseif (Get-GitText @("status", "--porcelain", "--", "clients")) {
            throw "your clients folder has uncommitted changes, so it was not rebuilt"
        } else {
            $npmExe = Find-Tool $Npm @("npm.cmd", "npm") @((Join-IfSet $programFiles "nodejs\npm.cmd"))
            if (-not $npmExe) { throw "npm was not found; install Node.js" }
            Invoke-Checked "npm ci" $npmExe @("ci", "--no-audit", "--no-fund") -WorkDir $clients
            Invoke-Checked "npm run build:extension" $npmExe @("run", "build:extension") -WorkDir $clients
            if (-not (Test-Path -LiteralPath $built)) { throw "the build left no $built" }
            Set-Content -LiteralPath $stamp -Value $tree -Encoding ASCII
            "rebuilt into clients\dist\extension"
        }
    } finally {
        $lock.Dispose()
    }
}
$todo.Add("Chrome: open chrome://extensions and press Reload on OnTheClock (then reload any open draft or league page).")

# ------------------------------------------------------------------ 5. jobs

Invoke-Step "Training jobs" {
    if (-not (Test-Path -LiteralPath (Join-Path $data "sleeper-big"))) {
        return "skipped: data\sleeper-big (the training drafts) is not in this clone, so nothing was queued"
    }
    $jobs = Join-Path $data "jobs"
    $queue = Join-Path $jobs "queue"
    New-Item -ItemType Directory -Force -Path $queue | Out-Null
    $files = @(Get-ChildItem -LiteralPath (Join-Path $ScriptDir "pc-jobs") -Filter "*.json" | Sort-Object Name)
    $added = 0
    $known = 0
    $bad = @()
    $when = (Get-Date).AddMinutes(-10)
    foreach ($file in $files) {
        $job = Get-Content -Raw -LiteralPath $file.FullName | ConvertFrom-Json
        $seen = @("queue", "running", "done", "failed", "rejected") |
            Where-Object { Test-Path -LiteralPath (Join-Path (Join-Path $jobs $_) "$($job.id).json") }
        if (@($seen).Count -gt 0 -or
            (Test-Path -LiteralPath (Join-Path (Join-Path $jobs "results") $job.id)) -or
            (Test-Path -LiteralPath (Join-Path $data $job.args.out))) {
            $known++
            continue
        }
        $check = Invoke-Bounded $Ontheclock @("jobs", "check", $file.FullName, "--data", $data) -Capture
        if ($check.Code -ne 0) { $bad += "$($job.id) ($($check.Err.Trim()))"; continue }
        # The runner takes the oldest first, and only files that have stopped changing.
        $target = Join-Path $queue "$($job.id).json"
        Copy-Item -LiteralPath $file.FullName -Destination "$target.tmp"
        $when = $when.AddSeconds(1)
        (Get-Item -LiteralPath "$target.tmp").LastWriteTime = $when
        Move-Item -LiteralPath "$target.tmp" -Destination $target
        $added++
    }
    $state.Queued = @(Get-ChildItem -LiteralPath $queue -Filter "*.json").Count
    if ($bad.Count -gt 0) { throw "queued $added, but these were refused: $($bad -join '; ')" }
    $note = "queued $added, $known already queued or run. None of them puts a model on the server by itself"
    if (Test-Path -LiteralPath (Join-Path $jobs "STOP")) { $note += ". data\jobs\STOP exists, so nothing runs until you delete it" }
    $note
}
if ($state.Queued -gt 0) {
    $todo.Add("Keep this PC on, awake and signed in for about a day while the training jobs run. Then say in the project chat that they ran.")
}

# ------------------------------------------------------------------ 6. Railway keys

$keyHelp = "Set the two Railway keys: docs\DEPLOY.md, step 5 (or run this command again and answer yes)."
Invoke-Step "Railway keys" {
    if ($RailwayKeys -eq "Skip") { return "skipped: asked to leave them alone" }
    $railwayExe = Find-Tool $Railway @("railway.cmd", "railway") @((Join-IfSet $env:APPDATA "npm\railway.cmd"))
    if (-not $railwayExe) { return "skipped: the Railway CLI was not found (docs\DEPLOY.md, step 1)" }
    $list = Invoke-Bounded $railwayExe @("variable", "list", "--service", $Service, "--json") -Capture -Seconds ([Math]::Min(120, $TimeLimitSeconds))
    if ($list.Code -ne 0) { return "skipped: could not read the service's variables (run 'railway login' and 'railway link')" }
    # The list holds every secret value: only the names are kept, and no error shows it.
    try { $names = @(($list.Out | ConvertFrom-Json).PSObject.Properties.Name) } catch { throw "Railway's answer was not understood" }
    $list = $null
    if ($names -notcontains "ONTHECLOCK_ACCOUNTS_DB") { throw "service '$Service' does not look like the server (no ONTHECLOCK_ACCOUNTS_DB); nothing was set" }
    $missing = @(@("ONTHECLOCK_DATA_KEY", "ONTHECLOCK_IMPORT_SALT") | Where-Object { $names -notcontains $_ })
    if ($missing.Count -eq 0) { $state.KeysReady = $true; return "both are already set; left as they are" }
    if ($RailwayKeys -eq "Ask") {
        Write-Host "Not set on the server yet: $($missing -join ', ')."
        Write-Host "Setting them makes the server keep emails and imported drafts encrypted, and restarts it once."
        Write-Host "They stay only on Railway. Never change or delete them afterwards."
        try { $answer = Read-Host "Type yes to set them now" } catch { $answer = "" }
        if ("$answer".Trim() -ne "yes") { return "skipped: not set" }
    }
    for ($i = 0; $i -lt $missing.Count; $i++) {
        $name = $missing[$i]
        $new = @("admin", "new-secret")
        if ($name -eq "ONTHECLOCK_IMPORT_SALT") { $new += "--hex" }
        $secret = Invoke-Bounded $Ontheclock $new -Capture
        $value = $secret.Out.Trim()
        if ($secret.Code -ne 0 -or $value -notmatch '^[A-Za-z0-9_-]{32,}$') { throw "could not make a key for $name" }
        $set = @("variable", "set", $name, "--stdin", "--service", $Service)
        if ($i -lt $missing.Count - 1) { $set += "--skip-deploys" }  # one restart, not two
        $run = Invoke-Bounded $railwayExe $set -InputText $value -Capture -Seconds ([Math]::Min(120, $TimeLimitSeconds))
        $value = $null
        $secret = $null
        if ($run.Code -ne 0) { throw "Railway did not take $name (exit code $($run.Code))" }
    }
    $state.KeysReady = $true
    "set $($missing -join ' and '); the server restarts once"
}
if (-not $state.KeysReady) { $todo.Add($keyHelp) }
$todo.Add("Once the keys are set, open each of your ESPN leagues once in Chrome.")

# ------------------------------------------------------------------ 7. check

Invoke-Step "Scheduled tasks exist" {
    $absent = @($taskNames | Where-Object { -not (Test-Task $_) })
    if ($absent.Count -gt 0) { throw "missing: $($absent -join ', ')" }
    "all $($taskNames.Count)"
}

exit (Write-Summary)
