<#
.SYNOPSIS
Sets up, once, a Windows task that keeps the PC job queue running on the latest main:
nobody has to pull or restart the runner by hand.

.DESCRIPTION
The job queue (backend README, "Queuing jobs on your PC") runs jobs that threads drop
into data\jobs\queue. This script registers a scheduled task that, at sign-in and then
every -EveryMinutes minutes:

  1. does nothing if a runner already holds data\jobs (a runner started by hand counts),
     or if data\jobs\STOP exists;
  2. otherwise brings its own copy of the code (-Checkout, a git worktree of this
     clone, never your working copy) to -Remote/-Branch, discarding nothing of yours;
  3. installs the backend into that copy's own .venv when the dependencies changed
     (uv if it is installed, else pip pinned to uv.lock), and checks that it starts;
  4. when clients/ changed on main, rebuilds the browser extension in that copy
     (npm ci, npm run build:extension) and puts it in <repo>\clients\dist\extension,
     the folder Chrome loads, so the extension keeps its id and settings; skipped while
     your own clients/ folder has uncommitted changes, and with -NoExtension;
  5. keeps the other PC tasks registered (deploy\pc-tasks.json): registers one that is
     missing or was made by an older version of its script, never one removed on purpose
     (-Action Unregister of that task leaves a marker), never makes or changes a token,
     and never touches this task;
  6. queues the waiting jobs of deploy\pc-jobs once (the same rules as home-setup.ps1:
     the allowlist check, never a job already queued, run or refused, nothing while
     data\jobs\STOP exists);
  7. runs `ontheclock jobs run --data <repo>\data --max-hours <RunnerHours>`; while a job
     runs, Windows is asked not to sleep (and told it may again when the job ends).

Steps 5 and 6 never stop the runner or the extension build: a failure is logged and
the next tick tries again. To switch them off without removing this task, create the
file <repo>\data\tasks\OFF (delete it to switch them on again).

Jobs such as crawls and retrains run for hours, and the runner copy can't move while
one runs. So while the runner runs, every -EveryMinutes minutes the task looks at main
again and, when clients/ changed, builds the extension in a second copy of its own
(-ExtensionCheckout, also a git worktree) and swaps it in the same way. A Tick that finds
a runner started by hand does the same before it stands aside. The extension is never
more than about -EveryMinutes minutes behind main, whatever the queue is doing.

The runner only stops between jobs, so a job is never cut short to update; with the
default -RunnerHours 1 a merge to main reaches the queue within about an hour of the
runner's next free moment. Its steps are logged to data\logs\job-runner.log and the
runner's own output to data\logs\job-runner-jobs.log.

Nothing is paid for and no admin rights are needed. The task runs as you, only while
you are signed in, one at a time, with no secrets (the runner also strips key-like
environment variables from every job). To pause the queue, create data\jobs\STOP;
delete it to resume.

.EXAMPLE
.\deploy\job-runner-task.ps1                       # show what would be set up (changes nothing)
.\deploy\job-runner-task.ps1 -Action Register      # set it up and start it (run once)
.\deploy\job-runner-task.ps1 -Action Status        # is it running, on which commit, last log lines
.\deploy\job-runner-task.ps1 -Action Unregister    # remove the task (add -RemoveCheckout to delete the copy)
#>
[CmdletBinding()]
param(
    [ValidateSet("Show", "Register", "Unregister", "Status", "Tick")]
    [string]$Action = "Show",
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$Checkout = "",
    [string]$ExtensionCheckout = "",
    [ValidateRange(0.01, 24)]
    [double]$RunnerHours = 1,
    [ValidateRange(5, 60)]
    [int]$EveryMinutes = 15,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9._/-]*$')]
    [string]$Remote = "origin",
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9._/-]*$')]
    [string]$Branch = "main",
    [string]$Git = "",
    [string]$Python = "",
    [string]$TaskName = "OnTheClock job runner",
    [switch]$NoStart,
    [switch]$NoExtension,
    [switch]$RemoveCheckout
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot "pc-tasks-lib.ps1")

function Test-OnWindows {
    # Windows PowerShell 5.1 (Desktop) has no $IsWindows, and StrictMode throws on
    # reading it, so the edition is tested first and $IsWindows only read on Core.
    if ($PSVersionTable.PSEdition -ne "Core") { return $true }
    return [bool]$IsWindows
}

function Assert-Windows {
    if (-not (Test-OnWindows)) {
        throw "Scheduled tasks need Windows; use -Action Show to see what would be registered."
    }
}

$script:Echo = $false
$RepoRoot = $RepoRoot.TrimEnd("\", "/")
if (-not $Checkout) {
    if ($env:LOCALAPPDATA) {
        $Checkout = Join-Path $env:LOCALAPPDATA "OnTheClock\job-runner"
    } else {
        $Checkout = Join-Path $HOME ".ontheclock/job-runner"
    }
}
# A path ending in a backslash would escape the closing quote of a quoted argument.
$Checkout = $Checkout.TrimEnd("\", "/")
# The extension's own copy, for building while a job holds the runner copy.
if (-not $ExtensionCheckout) { $ExtensionCheckout = "$Checkout-extension" }
$ExtensionCheckout = $ExtensionCheckout.TrimEnd("\", "/")
$Data = Join-Path $RepoRoot "data"
$Logs = Join-Path $Data "logs"
$Log = Join-Path $Logs "job-runner.log"
# The runner's own output goes to a file of its own: cmd.exe holds a file it appends to
# for as long as the program runs (up to -RunnerHours and the job), and no other step
# could write to job-runner.log meanwhile.
$RunLog = Join-Path $Logs "job-runner-jobs.log"
$Backend = Join-Path $Checkout "backend"
$Venv = Join-Path $Backend ".venv"
if (Test-OnWindows) {
    $VenvPython = Join-Path $Venv "Scripts\python.exe"
} else {
    $VenvPython = Join-Path $Venv "bin/python"
}
$Stamp = Join-Path $Venv "ontheclock-install.txt"
$FetchRef = "refs/ontheclock/job-runner"
$ExtensionRef = "refs/ontheclock/extension-build"
$ClientsDist = Join-Path (Join-Path $RepoRoot "clients") "dist"
$ExtensionTarget = Join-Path $ClientsDist "extension"
# Which clients/ tree the extension in $ExtensionTarget was built from. It sits beside
# that folder (git-ignored), so both copies know what is already there.
$ExtensionStamp = Join-Path $ClientsDist "ontheclock-build.txt"
$ExtensionLock = Join-Path $ClientsDist "ontheclock-build.lock"
$MaxLogBytes = 5MB
$Invariant = [Globalization.CultureInfo]::InvariantCulture
$Hours = $RunnerHours.ToString($Invariant)

# ------------------------------------------------------------------ helpers

function Write-Log([string]$text) {
    New-Item -ItemType Directory -Force -Path $Logs | Out-Null
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text
    Add-Content -Path $Log -Value $line -Encoding UTF8
    if ($script:Echo) { Write-Host $text }
}

function Format-Argument([string]$value) {
    if (Test-OnWindows) { return '"' + $value + '"' }
    return "'" + $value.Replace("'", "'\''") + "'"
}

function New-LoggedStart {
    # The ProcessStartInfo Invoke-Logged and Start-Logged run: a program with everything
    # it prints appended to $target, through cmd.exe (sh elsewhere).
    param([string]$Program, [string[]]$Arguments, [string]$WorkDir, [string]$Target)
    $words = @(Format-Argument $Program) + @($Arguments | ForEach-Object { Format-Argument $_ })
    $line = ($words -join " ") + " >> " + (Format-Argument $Target) + " 2>&1"
    $start = New-Object Diagnostics.ProcessStartInfo
    if (Test-OnWindows) {
        # Started directly, so that no PowerShell version re-quotes the command line.
        $start.FileName = Join-Path $env:SystemRoot "System32\cmd.exe"
        $start.Arguments = '/d /s /c "' + $line + '"'
    } else {
        $start.FileName = "/bin/sh"
        $start.ArgumentList.Add("-c")
        $start.ArgumentList.Add($line)
    }
    $start.WorkingDirectory = $WorkDir
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    return $start
}

function Start-Logged {
    # Like Invoke-Logged, but returns the running process instead of waiting for it.
    param([string]$Program, [string[]]$Arguments, [string]$WorkDir = $RepoRoot, [string]$LogFile = $Log)
    New-Item -ItemType Directory -Force -Path $Logs | Out-Null
    return [Diagnostics.Process]::Start((New-LoggedStart $Program $Arguments $WorkDir $LogFile))
}

function Wait-Runner {
    # Waits for the runner to exit, calling $between every $everyMs while it runs, and
    # returns its exit code. A failing $between is logged and never stops the wait.
    param([Diagnostics.Process]$Process, [int]$EveryMs, [scriptblock]$Between)
    while (-not $Process.WaitForExit($EveryMs)) {
        try { & $Between } catch { Write-Log "while the runner runs: $($_.Exception.Message)" }
    }
    # The overload without a timeout also waits for redirected output, so ExitCode is set.
    $Process.WaitForExit()
    return $Process.ExitCode
}

function Watch-Runner([Diagnostics.Process]$process, [string]$gitExe) {
    # A job can hold the runner copy for hours; meanwhile the extension is built aside,
    # every -EveryMinutes minutes, unless -NoExtension.
    $between = { if (-not $NoExtension) { Update-ExtensionAside $gitExe } }
    return (Wait-Runner $process ($EveryMinutes * 60000) $between)
}

function Invoke-Logged {
    # Runs a program with everything it prints appended to the log, through cmd.exe (sh
    # elsewhere): Windows PowerShell turns a native program's stderr into errors, which
    # with ErrorActionPreference Stop would end the script on git's progress lines.
    # -TimeoutSeconds (when set) stops the program and its children after that long: exit code 124.
    param([string]$Program, [string[]]$Arguments, [string]$WorkDir = $RepoRoot, [switch]$Quiet, [string]$LogFile = $Log, [int]$TimeoutSeconds = 0)
    New-Item -ItemType Directory -Force -Path $Logs | Out-Null
    $target = $LogFile
    if ($Quiet) { if (Test-OnWindows) { $target = "NUL" } else { $target = "/dev/null" } }
    $process = [Diagnostics.Process]::Start((New-LoggedStart $Program $Arguments $WorkDir $target))
    if ($TimeoutSeconds -gt 0 -and -not $process.WaitForExit($TimeoutSeconds * 1000)) {
        if (Test-OnWindows) { & taskkill.exe /T /F /PID $process.Id | Out-Null } else { $process.Kill() }
        [void]$process.WaitForExit(10000)
        Write-Log "stopped after $TimeoutSeconds seconds: $(Split-Path $Program -Leaf)"
        return 124
    }
    $process.WaitForExit()
    return $process.ExitCode
}

function Find-Git {
    if ($Git) {
        if (-not (Test-Path $Git)) { throw "-Git $Git does not exist." }
        return $Git
    }
    $found = Get-Command git -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    $candidates = @()
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($base) { $candidates += (Join-Path $base "Git\cmd\git.exe") }
    }
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Git\cmd\git.exe") }
    $vswhere = ""
    if (${env:ProgramFiles(x86)}) { $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe" }
    if ($vswhere -and (Test-Path $vswhere)) {
        foreach ($vs in @(& $vswhere -all -property installationPath)) {
            $candidates += (Join-Path $vs "Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd\git.exe")
        }
    }
    foreach ($candidate in $candidates) { if (Test-Path $candidate) { return $candidate } }
    throw "git was not found on PATH, in Program Files or in Visual Studio; pass -Git <path to git.exe>."
}

function Find-Uv {
    $found = Get-Command uv -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($candidate in @((Join-Path $HOME ".local\bin\uv.exe"), (Join-Path $HOME ".cargo\bin\uv.exe"))) {
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Test-PythonVersion([string]$program) {
    $ok = & $program -c "import sys; print(sys.version_info >= (3, 13))" 2>$null
    return ($LASTEXITCODE -eq 0 -and "$ok".Trim() -eq "True")
}

function Find-BasePython {
    # A Python 3.13+ to make the venv from: -Python, then the backend venv of this clone
    # (its base Python is used), then python on PATH (not the Microsoft Store stub).
    $candidates = @()
    if ($Python) { $candidates += $Python }
    $candidates += (Join-Path $RepoRoot "backend\.venv\Scripts\python.exe")
    $candidates += (Join-Path $RepoRoot "backend/.venv/bin/python")
    foreach ($name in @("python", "python3")) {
        $found = Get-Command $name -ErrorAction SilentlyContinue
        if ($found -and $found.Source -notmatch "WindowsApps") { $candidates += $found.Source }
    }
    foreach ($candidate in $candidates) {
        if ((Test-Path $candidate) -and (Test-PythonVersion $candidate)) { return $candidate }
    }
    throw "No Python 3.13 or newer was found (and uv is not installed); pass -Python <path to python.exe>."
}

function Get-RunnerState {
    # 0: no runner holds data\jobs; 3: one does; anything else: the venv can't tell.
    if (-not (Test-Path $VenvPython)) { return -1 }
    return (Invoke-Logged $VenvPython @("-I", "-m", "ontheclock.cli", "jobs", "status", "--data", $Data) -Quiet)
}

function Get-CheckoutCommit([string]$gitExe) {
    if (-not (Test-Path (Join-Path $Checkout ".git"))) { return "(no copy yet)" }
    $commit = & $gitExe -C $Checkout log -1 --format="%h %cs %s" 2>$null
    return "$commit"
}

# ------------------------------------------------------------------ steps

function Update-Checkout([string]$gitExe, [string]$copy = $Checkout, [string]$ref = $FetchRef, [string]$what = "runner") {
    # Brings a copy of the task's own (a detached git worktree of this clone) to
    # -Remote/-Branch, through $ref: the runner copy, or the extension's copy.
    $refspec = "+${Branch}:$ref"
    if (-not (Test-Path (Join-Path $copy ".git"))) {
        if ((Test-Path $copy) -and @(Get-ChildItem -Force $copy).Count -gt 0) {
            throw "$copy exists and is not a $what copy; move it away or pass another path."
        }
        Write-Log "creating the $what copy at $copy"
        if ((Invoke-Logged $gitExe @("-C", $RepoRoot, "fetch", "--quiet", $Remote, $refspec)) -ne 0) {
            throw "git fetch $Remote $Branch failed (see $Log)."
        }
        New-Item -ItemType Directory -Force -Path (Split-Path $copy -Parent) | Out-Null
        if ((Invoke-Logged $gitExe @("-C", $RepoRoot, "worktree", "add", "--detach", $copy, $ref)) -ne 0) {
            throw "git worktree add failed (see $Log)."
        }
        return
    }
    if ((Invoke-Logged $gitExe @("-C", $copy, "fetch", "--quiet", $Remote, $refspec)) -ne 0) {
        throw "git fetch $Remote $Branch failed (see $Log)."
    }
    # The copy is the task's own: anything changed in it is put back.
    if ((Invoke-Logged $gitExe @("-C", $copy, "checkout", "--quiet", "--force", "--detach", $ref)) -ne 0) {
        throw "git checkout of $Remote/$Branch failed (see $Log)."
    }
}

function Get-InstallStamp {
    $parts = foreach ($name in @("pyproject.toml", "uv.lock")) {
        (Get-FileHash -Algorithm SHA256 -Path (Join-Path $Backend $name)).Hash
    }
    return ($parts -join " ")
}

function Update-Venv {
    $want = Get-InstallStamp
    if ((Test-Path $VenvPython) -and (Test-Path $Stamp) -and ((Get-Content -Raw $Stamp).Trim() -eq $want)) {
        return
    }
    $uv = Find-Uv
    if ($uv) {
        Write-Log "installing the backend with uv (dependencies changed or first run)"
        if ((Invoke-Logged $uv @("sync", "--frozen", "--no-dev") -WorkDir $Backend) -ne 0) {
            throw "uv sync failed (see $Log)."
        }
    } else {
        Write-Log "installing the backend with pip, pinned to uv.lock (dependencies changed or first run)"
        if (-not (Test-Path $VenvPython)) {
            $base = Find-BasePython
            if ((Invoke-Logged $base @("-m", "venv", $Venv)) -ne 0) { throw "python -m venv failed (see $Log)." }
        }
        $pins = Join-Path $Venv "constraints.txt"
        $helper = Join-Path (Join-Path $Checkout "deploy") "lock-constraints.py"
        if ((Invoke-Logged $VenvPython @("-I", $helper, (Join-Path $Backend "uv.lock")) -Quiet) -ne 0) {
            throw "could not read backend\uv.lock."
        }
        $lines = & $VenvPython -I $helper (Join-Path $Backend "uv.lock")
        Set-Content -Path $pins -Value $lines -Encoding ASCII
        $pip = @("-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-c", $pins, "-e", $Backend)
        if ((Invoke-Logged $VenvPython $pip) -ne 0) { throw "pip install failed (see $Log)." }
    }
    Set-Content -Path $Stamp -Value $want -Encoding ASCII
}

function Find-Npm {
    foreach ($name in @("npm.cmd", "npm")) {
        $found = Get-Command $name -ErrorAction SilentlyContinue
        if ($found) { return $found.Source }
    }
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($base) {
            $candidate = Join-Path $base "nodejs\npm.cmd"
            if (Test-Path $candidate) { return $candidate }
        }
    }
    return $null
}

function Set-ExtensionFolder([string]$source, [string]$target) {
    # Puts a copy of $source at $target with the old folder kept aside as $target.old
    # until the new one is in place: Chrome's folder is never left missing, and a
    # failure puts the old one back. A run cut short leaves .old for the next run to
    # restore (when $target is missing) or delete (when it is there).
    $fresh = "$target.new"
    $old = "$target.old"
    if (Test-Path $fresh) { Remove-Item -Recurse -Force $fresh }
    if (Test-Path $old) {
        if (Test-Path $target) { Remove-Item -Recurse -Force $old } else { Move-Item $old $target }
    }
    New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
    Copy-Item -Recurse -Path $source -Destination $fresh
    if (Test-Path $target) { Move-Item $target $old }
    try {
        Move-Item $fresh $target
    } catch {
        if ((Test-Path $old) -and -not (Test-Path $target)) { Move-Item $old $target }
        throw
    }
    if (Test-Path $old) { Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue }
}

function Test-ExtensionCurrent([string]$tree) {
    # True when the folder Chrome loads already holds a build of this clients/ tree.
    return ((Test-Path $ExtensionStamp) -and (Test-Path (Join-Path $ExtensionTarget "manifest.json")) -and
        ((Get-Content -Raw $ExtensionStamp).Trim() -eq $tree))
}

function Lock-Extension {
    # An open handle no other process may share, or $null when one already holds it:
    # never two builds swapping the folder at once.
    New-Item -ItemType Directory -Force -Path $ClientsDist | Out-Null
    try {
        return [IO.File]::Open($ExtensionLock, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    } catch {
        return $null
    }
}

function Update-Extension([string]$gitExe, [string]$copy = $Checkout) {
    # Builds in a copy of the task's own, then swaps the result into the folder Chrome
    # loads in your clone (git-ignored, so no tracked file changes). Never fails the runner.
    $clients = Join-Path $copy "clients"
    $built = Join-Path (Join-Path $clients "dist") "extension"
    $tree = "$(& $gitExe -C $copy rev-parse HEAD:clients)".Trim()
    if (Test-ExtensionCurrent $tree) { return }
    $mine = @(& $gitExe -C $RepoRoot status --porcelain -- clients)
    if ($mine.Count -gt 0) {
        Write-Log "extension not rebuilt: your clients\ folder has uncommitted changes (it is retried next time)"
        return
    }
    $npm = Find-Npm
    if (-not $npm) {
        Write-Log "extension not rebuilt: npm (Node.js) was not found"
        return
    }
    $lock = Lock-Extension
    if ($null -eq $lock) {
        Write-Log "extension not rebuilt: another build is running (it is retried next time)"
        return
    }
    try {
        # Another builder may have finished this tree while this one waited.
        if (Test-ExtensionCurrent $tree) { return }
        Write-Log "building the extension (clients/ changed)"
        if ((Invoke-Logged $npm @("ci", "--no-audit", "--no-fund") -WorkDir $clients) -ne 0) {
            Write-Log "extension not rebuilt: npm ci failed"
            return
        }
        if ((Invoke-Logged $npm @("run", "build:extension") -WorkDir $clients) -ne 0 -or
            -not (Test-Path (Join-Path $built "manifest.json"))) {
            Write-Log "extension not rebuilt: the build failed"
            return
        }
        Set-ExtensionFolder $built $ExtensionTarget
        Set-Content -Path $ExtensionStamp -Value $tree -Encoding ASCII
        Write-Log "extension updated in $ExtensionTarget"
    } finally {
        $lock.Dispose()
    }
}

function Update-ExtensionAside([string]$gitExe) {
    # For when a runner holds the runner copy (a job can run for hours): looks at main
    # and, only when clients/ changed there, builds in the extension's own copy. Quiet
    # when nothing changed, as it runs every few minutes.
    if ((Invoke-Logged $gitExe @("-C", $RepoRoot, "fetch", "--quiet", $Remote, "+${Branch}:$ExtensionRef")) -ne 0) {
        throw "git fetch $Remote $Branch failed (see $Log)."
    }
    $tree = "$(& $gitExe -C $RepoRoot rev-parse "${ExtensionRef}:clients")".Trim()
    if (Test-ExtensionCurrent $tree) { return }
    Update-Checkout $gitExe $ExtensionCheckout $ExtensionRef "extension"
    Update-Extension $gitExe $ExtensionCheckout
}

function Limit-Log {
    foreach ($file in @($Log, $RunLog)) {
        if ((Test-Path $file) -and (Get-Item $file).Length -gt $MaxLogBytes) {
            Move-Item -Force $file "$file.1"
        }
    }
}

function Test-LogWritable {
    # False while another program holds job-runner.log, as a runner started by an
    # older version of this script does (it appended its own output there).
    if (-not (Test-Path $Log)) { return $true }
    try {
        $stream = [IO.File]::Open($Log, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        $stream.Dispose()
        return $true
    } catch {
        return $false
    }
}

function Update-Runner([string]$gitExe) {
    Update-Checkout $gitExe
    Update-Venv
    $state = Get-RunnerState
    if ($state -ne 0 -and $state -ne 3) {
        throw "the installed backend does not start (``ontheclock jobs status`` exited $state; see $Log)."
    }
    return $state
}

function Get-ModelsTokenFile {
    return (Join-Path ([Environment]::GetFolderPath("UserProfile")) ".ontheclock\models_token.dpapi")
}

function Invoke-Housekeeping {
    # Keeps the other PC tasks registered and the waiting jobs queued, from the runner
    # copy's files (the latest main). Never throws: the runner and the extension build
    # come first, and the next tick tries again.
    param(
        [string]$ScriptDir = (Join-Path $Checkout "deploy"),
        [scriptblock]$TaskExists = { param($name) [bool](Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) },
        [scriptblock]$Register = $null,
        [scriptblock]$Check = $null
    )
    try {
        if (Test-Path (Join-Path (Join-Path $Data "tasks") "OFF")) { return }
        if (-not (Test-Path (Join-Path $ScriptDir "pc-tasks.json"))) { return }
        if (-not $Register) {
            $Register = {
                param([string]$scriptPath)
                $shell = (Get-Process -Id $PID).Path
                return (Invoke-Logged $shell @("-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", $scriptPath,
                    "-Action", "Register", "-RepoRoot", $RepoRoot) -TimeoutSeconds 300)
            }
        }
        if (-not $Check) {
            $Check = {
                param([string]$path)
                $code = Invoke-Logged $VenvPython @("-I", "-m", "ontheclock.cli", "jobs", "check", $path, "--data", $Data) -TimeoutSeconds 120
                return @{ Code = $code; Err = "see $Log" }
            }
        }
        $null = Sync-PcTasks -ScriptDir $ScriptDir -RepoRoot $RepoRoot -TokenFile (Get-ModelsTokenFile) `
            -TaskExists $TaskExists -Register $Register -OnLog { param($line) Write-Log $line }
    } catch {
        Write-Log "tasks not checked: $($_.Exception.Message)"
    }
    try {
        if (Test-Path (Join-Path (Join-Path $Data "tasks") "OFF")) { return }
        if (-not $Check -or -not (Test-Path (Join-Path $ScriptDir "pc-jobs"))) { return }
        $jobs = Add-WaitingJobs -JobsSource (Join-Path $ScriptDir "pc-jobs") -Data $Data -Check $Check -RespectStop
        if ($jobs.Added -gt 0) { Write-Log "queued $($jobs.Added) waiting job(s) from deploy\pc-jobs" }
        foreach ($bad in $jobs.Bad) { Write-Log "job not queued: $bad" }
    } catch {
        Write-Log "jobs not queued: $($_.Exception.Message)"
    }
}

function Invoke-Tick {
    if (-not (Test-Path $Data)) { throw "no data folder at $Data" }
    # Quiet when there is nothing to do: this runs every few minutes.
    if (Test-Path (Join-Path (Join-Path $Data "jobs") "STOP")) { return }
    if ((Get-RunnerState) -eq 3) {
        # A runner started by hand holds the queue: keep the extension current anyway.
        if (-not $NoExtension) {
            try { Update-ExtensionAside (Find-Git) } catch { Write-Log "extension not rebuilt: $($_.Exception.Message)" }
        }
        Invoke-Housekeeping
        return
    }
    $gitExe = Find-Git
    try {
        $state = Update-Runner $gitExe
    } catch {
        Write-Log "update failed: $($_.Exception.Message)"
        throw
    }
    if (-not $NoExtension) {
        try { Update-Extension $gitExe } catch { Write-Log "extension not rebuilt: $($_.Exception.Message)" }
    }
    Invoke-Housekeeping
    if ($state -eq 3) {
        Write-Log "another runner holds data\jobs; this one starts later"
        return
    }
    Limit-Log
    Write-Log "starting the runner on $(Get-CheckoutCommit $gitExe), for up to $Hours h between jobs (its output: $RunLog)"
    $runner = Start-Logged $VenvPython @("-I", "-m", "ontheclock.cli", "jobs", "run", "--data", $Data, "--max-hours", $Hours) -WorkDir $Data -LogFile $RunLog
    $code = Watch-Runner $runner $gitExe
    Write-Log "runner exited with code $code"
    exit $code
}

function Get-TaskArguments {
    $script = Join-Path (Join-Path $Checkout "deploy") "job-runner-task.ps1"
    $words = @(
        "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-File", "`"$script`"",
        "-Action", "Tick", "-RepoRoot", "`"$RepoRoot`"", "-Checkout", "`"$Checkout`"",
        "-RunnerHours", $Hours, "-EveryMinutes", $EveryMinutes, "-Remote", $Remote, "-Branch", $Branch,
        "-ExtensionCheckout", "`"$ExtensionCheckout`""
    )
    if ($Git) { $words += @("-Git", "`"$Git`"") }
    if ($Python) { $words += @("-Python", "`"$Python`"") }
    if ($NoExtension) { $words += "-NoExtension" }
    return ($words -join " ")
}

# ------------------------------------------------------------------ actions

switch ($Action) {
    "Show" {
        Write-Output "Task:     $TaskName"
        Write-Output "Runs:     at sign-in and every $EveryMinutes minutes, as $([Environment]::UserName), while signed in"
        Write-Output "Does:     if no runner holds $Data\jobs: update $Checkout to $Remote/$Branch,"
        Write-Output "          install the backend there if its dependencies changed, then"
        if (-not $NoExtension) {
            Write-Output "          rebuild the extension into $(Join-Path $RepoRoot 'clients')\dist\extension when clients/ changed,"
            Write-Output "          (while a runner runs: every $EveryMinutes minutes, built in $ExtensionCheckout)"
        }
        Write-Output "          keep the other tasks (deploy\pc-tasks.json) registered and queue the waiting jobs (deploy\pc-jobs),"
        Write-Output "          (switched off while $(Join-Path (Join-Path $Data 'tasks') 'OFF') exists),"
        Write-Output "          ontheclock jobs run --data `"$Data`" --max-hours $Hours (Windows stays awake while a job runs)"
        Write-Output "Command:  wscript.exe //B //Nologo `"$(Join-Path $PSScriptRoot 'hidden-launch.vbs')`" powershell.exe $(Get-TaskArguments)"
        Write-Output "Log:      $Log"
        Write-Output "Nothing was changed. Use -Action Register to set it up."
    }
    "Register" {
        Assert-Windows
        if (-not (Test-Path (Join-Path $RepoRoot ".git"))) { throw "$RepoRoot is not a git clone; pass -RepoRoot." }
        if (-not (Test-Path $Data)) { throw "no data folder at $Data" }
        $gitExe = Find-Git
        if (-not (Test-LogWritable)) {
            throw ("A runner started by an older version of this task still holds $Log, so nothing can be logged. " +
                "If ``.\deploy\job-runner-task.ps1 -Action Status`` shows no running job, stop it with " +
                "Stop-ScheduledTask -TaskName '$TaskName' (or wait for it to end, within $Hours h of its last job), then run this again.")
        }
        $script:Echo = $true
        Write-Output "Setting up the runner copy at $Checkout (the first time installs the backend: a few minutes)."
        $null = Update-Runner $gitExe
        if (-not $NoExtension) {
            try { Update-Extension $gitExe } catch { Write-Log "extension not rebuilt: $($_.Exception.Message)" }
        }
        $script:Echo = $false
        $taskAction = New-ScheduledTaskAction -Execute "wscript.exe" -Argument ("//B //Nologo `"" + (Join-Path $PSScriptRoot "hidden-launch.vbs") + "`" powershell.exe " + (Get-TaskArguments)) -WorkingDirectory $Data
        $atLogOn = New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
        $repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes)
        $settings = New-ScheduledTaskSettingsSet `
            -StartWhenAvailable `
            -MultipleInstances IgnoreNew `
            -ExecutionTimeLimit (New-TimeSpan -Hours ([Math]::Ceiling($RunnerHours) + 16)) `
            -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries `
            -DontStopOnIdleEnd
        $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger @($atLogOn, $repeat) `
            -Settings $settings -Principal $principal -Force | Out-Null
        Write-Output "Registered '$TaskName' on $(Get-CheckoutCommit $gitExe)."
        if (-not $NoStart) {
            Start-ScheduledTask -TaskName $TaskName
            Write-Output "Started it. If a runner you started by hand is still running, the task waits for it to end."
        }
        Write-Output "Check on it with: .\deploy\job-runner-task.ps1 -Action Status"
    }
    "Unregister" {
        Assert-Windows
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "Removed '$TaskName'. A runner it started finishes its current job and stops within $Hours h."
        } else {
            Write-Output "No task named '$TaskName'; nothing to remove."
        }
        if ($RemoveCheckout -and (Test-Path (Join-Path $Checkout ".git"))) {
            if ((Get-RunnerState) -eq 3) {
                Write-Output "A runner is still running; the copy at $Checkout is kept. Run this again once it has stopped."
            } else {
                $gitExe = Find-Git
                if ((Invoke-Logged $gitExe @("-C", $RepoRoot, "worktree", "remove", "--force", $Checkout)) -ne 0) {
                    throw "git worktree remove failed (see $Log)."
                }
                $null = Invoke-Logged $gitExe @("-C", $RepoRoot, "update-ref", "-d", $FetchRef)
                Write-Output "Removed the runner copy at $Checkout."
                if (Test-Path (Join-Path $ExtensionCheckout ".git")) {
                    if ((Invoke-Logged $gitExe @("-C", $RepoRoot, "worktree", "remove", "--force", $ExtensionCheckout)) -ne 0) {
                        throw "git worktree remove failed (see $Log)."
                    }
                    Write-Output "Removed the extension's copy at $ExtensionCheckout."
                }
                $null = Invoke-Logged $gitExe @("-C", $RepoRoot, "update-ref", "-d", $ExtensionRef)
            }
        }
    }
    "Status" {
        if (Test-OnWindows) {
            $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
            if ($task) {
                $info = $task | Get-ScheduledTaskInfo
                Write-Output "Task:     $($task.State); last run $($info.LastRunTime) (result $($info.LastTaskResult)); next $($info.NextRunTime)"
            } else {
                Write-Output "Task:     not registered (use -Action Register)"
            }
        }
        $gitExe = $null
        try { $gitExe = Find-Git } catch { Write-Output "Git:      $($_.Exception.Message)" }
        if ($gitExe) { Write-Output "Copy:     $Checkout at $(Get-CheckoutCommit $gitExe)" }
        if (Test-Path $VenvPython) {
            Write-Output "Queue:"
            & $VenvPython -I -m ontheclock.cli jobs status --data $Data | ForEach-Object { Write-Output "          $_" }
        } else {
            Write-Output "Queue:    the runner copy has no backend installed yet"
        }
        if (Test-Path $Log) {
            Write-Output "Log ($Log), last lines:"
            Get-Content -Tail 15 $Log | ForEach-Object { Write-Output "          $_" }
        }
        if (Test-Path $RunLog) {
            Write-Output "Runner output ($RunLog), last lines:"
            Get-Content -Tail 15 $RunLog | ForEach-Object { Write-Output "          $_" }
        }
    }
    "Tick" {
        Invoke-Tick
    }
}
