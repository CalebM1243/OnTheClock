<#
.SYNOPSIS
Shared helpers of the PC tasks (dot-sourced by deploy\job-runner-task.ps1, home-setup.ps1
and the task scripts): the list of tasks, the "removed on purpose" markers, keeping the
tasks registered, queueing waiting jobs, and finding the newest working ontheclock.

.DESCRIPTION
Nothing here runs by itself. Written for Windows PowerShell 5.1 as well as PowerShell 7 (no PowerShell 7-only
operators). The state it keeps is in <repo>\data\tasks (git-ignored):

  removed\<task>.txt   the owner removed that task on purpose (-Action Unregister); the
                       job runner's tick leaves it removed until -Action Register by hand
  stamps\<task>.txt    what the registered task was made from (a hash of its script)
  noted\<task>.txt    why a task was skipped (logged once, not at every tick)
  failed\<task>.txt    a registration that failed (not tried again for an hour)
  OFF                  while this file exists the tick registers no task and queues no job
#>

function Get-TaskSlug([string]$Name) {
    return (($Name.ToLowerInvariant() -replace '[^a-z0-9]+', '-').Trim('-'))
}

function Get-TaskStateDir([string]$RepoRoot, [string]$Kind) {
    $dir = Join-Path (Join-Path $RepoRoot "data") "tasks"
    if ($Kind) { $dir = Join-Path $dir $Kind }
    return $dir
}

function Get-PcTaskList([string]$ScriptDir) {
    # The tasks the job runner's tick keeps registered (not the job runner itself).
    $file = Join-Path $ScriptDir "pc-tasks.json"
    if (-not (Test-Path -LiteralPath $file)) { throw "no task list at $file" }
    $list = Get-Content -Raw -LiteralPath $file | ConvertFrom-Json
    return @($list.tasks)
}

function Get-PcTaskNames([string]$ScriptDir) {
    # Every task of this PC, the job runner first.
    $list = Get-Content -Raw -LiteralPath (Join-Path $ScriptDir "pc-tasks.json") | ConvertFrom-Json
    return @(@($list.runner) + @($list.tasks | ForEach-Object { $_.name }))
}

function Set-TaskRemoved([string]$RepoRoot, [string]$TaskName) {
    # Called by a task script's -Action Unregister. Never fails the removal.
    try {
        $dir = Get-TaskStateDir $RepoRoot "removed"
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        Set-Content -LiteralPath (Join-Path $dir ("{0}.txt" -f (Get-TaskSlug $TaskName))) -Encoding ASCII -Value @(
            "'$TaskName' was removed on purpose with -Action Unregister.",
            "The job runner's tick leaves it removed. Run its script with -Action Register to bring it back.")
        Remove-Item -LiteralPath (Join-Path (Get-TaskStateDir $RepoRoot "stamps") ("{0}.txt" -f (Get-TaskSlug $TaskName))) -Force -ErrorAction SilentlyContinue
    } catch {
        Write-Verbose "could not leave a marker: $($_.Exception.Message)"
    }
}

function Clear-TaskRemoved([string]$RepoRoot, [string]$TaskName) {
    # Called by a task script's -Action Register (by hand or by the tick).
    try {
        Remove-Item -LiteralPath (Join-Path (Get-TaskStateDir $RepoRoot "removed") ("{0}.txt" -f (Get-TaskSlug $TaskName))) -Force -ErrorAction SilentlyContinue
    } catch {
        Write-Verbose "could not clear a marker: $($_.Exception.Message)"
    }
}

function Test-TaskRemoved([string]$RepoRoot, [string]$TaskName) {
    return (Test-Path -LiteralPath (Join-Path (Get-TaskStateDir $RepoRoot "removed") ("{0}.txt" -f (Get-TaskSlug $TaskName))))
}

function Get-TaskFingerprint([string]$ScriptDir, [string]$ScriptFile) {
    # What a registered task is made from: its script and the files every task shares.
    $parts = foreach ($name in @($ScriptFile, "hidden-launch.vbs", "pc-tasks-lib.ps1")) {
        $path = Join-Path $ScriptDir $name
        if (Test-Path -LiteralPath $path) { (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash } else { "-" }
    }
    return ($parts -join " ")
}

function Sync-PcTasks {
    <#
    Registers what is missing or was made by an older version of its script. Returns
    one line per task. Never throws for one task: a failure is logged and the rest go on.
      -TaskExists  { param($name) -> bool }      is it registered?
      -Register    { param($scriptPath) -> exit code }  runs the task script's -Action Register
      -OnLog       { param($line) }
    It never makes or changes a token: a task that needs one is skipped when none is kept.
    #>
    param(
        [string]$ScriptDir, [string]$RepoRoot, [string]$TokenFile,
        [scriptblock]$TaskExists, [scriptblock]$Register, [scriptblock]$OnLog
    )
    $lines = New-Object System.Collections.Generic.List[string]
    $say = {
        param([string]$Text)
        $lines.Add($Text)
        try { & $OnLog $Text } catch { Write-Verbose "log failed" }
    }
    try {
        $tasks = Get-PcTaskList $ScriptDir
    } catch {
        & $say "tasks not checked: $($_.Exception.Message)"
        return @($lines)
    }
    $stampDir = Get-TaskStateDir $RepoRoot "stamps"
    # A reason for skipping a task is logged once, not at every tick (the log stays quiet).
    $sayOnce = {
        param([string]$Name, [string]$Text)
        $noted = Join-Path (Get-TaskStateDir $RepoRoot "noted") ("{0}.txt" -f (Get-TaskSlug $Name))
        try {
            if ((Test-Path -LiteralPath $noted) -and ((Get-Content -Raw -LiteralPath $noted).Trim() -eq $Text)) { return }
            New-Item -ItemType Directory -Force -Path (Split-Path $noted -Parent) | Out-Null
            Set-Content -LiteralPath $noted -Value $Text -Encoding ASCII
        } catch { Write-Verbose "could not note a skip" }
        & $say $Text
    }
    foreach ($task in $tasks) {
        $name = [string]$task.name
        $markFailed = $null
        try {
            if (Test-TaskRemoved $RepoRoot $name) { continue }
            # The one path taken from a data file: a plain file name, never a folder or "..".
            if ([string]$task.script -notmatch '^[A-Za-z0-9-]+-task\.ps1$') {
                & $sayOnce $name "task '$name' skipped: '$($task.script)' is not a plain task script file name"
                continue
            }
            $scriptPath = Join-Path $ScriptDir ([string]$task.script)
            if (-not (Test-Path -LiteralPath $scriptPath)) {
                & $sayOnce $name "task '$name' skipped: $($task.script) is not in this copy of the code"
                continue
            }
            if ($task.needsToken -and -not (Test-Path -LiteralPath $TokenFile -PathType Leaf)) {
                & $sayOnce $name "task '$name' skipped: it needs the models token, and none is kept here (run deploy\model-promote-task.ps1 -Action Register once)"
                continue
            }
            $stampFile = Join-Path $stampDir ("{0}.txt" -f (Get-TaskSlug $name))
            $want = Get-TaskFingerprint $ScriptDir ([string]$task.script)
            $exists = [bool](& $TaskExists $name)
            $have = ""
            if (Test-Path -LiteralPath $stampFile) { $have = (Get-Content -Raw -LiteralPath $stampFile).Trim() }
            if ($exists -and $have -eq $want) { continue }
            # A registration that failed is not tried again for an hour (unless the script
            # changed), so a script that always fails does not start a PowerShell every tick.
            $failedFile = Join-Path (Get-TaskStateDir $RepoRoot "failed") ("{0}.txt" -f (Get-TaskSlug $name))
            if ((Test-Path -LiteralPath $failedFile) -and
                ((Get-Content -Raw -LiteralPath $failedFile).Trim() -eq $want) -and
                ((Get-Item -LiteralPath $failedFile).LastWriteTime -gt (Get-Date).AddHours(-1))) { continue }
            $markFailed = {
                try {
                    New-Item -ItemType Directory -Force -Path (Split-Path $failedFile -Parent) | Out-Null
                    Set-Content -LiteralPath $failedFile -Value $want -Encoding ASCII
                } catch { Write-Verbose "could not note the failure" }
            }
            $why = "missing"
            if ($exists) { $why = "made by an older version of its script" }
            & $say "registering task '$name' ($why)"
            $code = & $Register $scriptPath
            if ($null -ne $code -and [int]$code -ne 0) {
                & $markFailed
                & $say "task '$name' not registered: its script exited with code $code (tried again in an hour, or when the script changes)"
                continue
            }
            Remove-Item -LiteralPath $failedFile -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath (Join-Path (Get-TaskStateDir $RepoRoot "noted") ("{0}.txt" -f (Get-TaskSlug $name))) -Force -ErrorAction SilentlyContinue
            New-Item -ItemType Directory -Force -Path $stampDir | Out-Null
            Set-Content -LiteralPath $stampFile -Value $want -Encoding ASCII
            & $say "task '$name' registered"
        } catch {
            if ($markFailed) { & $markFailed }
            & $say "task '$name' not registered: $($_.Exception.Message) (tried again in an hour, or when the script changes)"
        }
    }
    return @($lines)
}

function Add-WaitingJobs {
    <#
    Queues the job files of deploy\pc-jobs that were never queued, run, refused or set
    aside (data\jobs\superseded), oldest name first. Returns @{ Skipped; Added; Known; Bad; Queued; Stopped }.
      -Check  { param($path) -> @{ Code; Err } }   the allowlist check (ontheclock jobs check)
      -RespectStop  queue nothing while data\jobs\STOP exists (the tick); without it the
                    jobs are queued and the STOP file only stops them from running
    #>
    param([string]$JobsSource, [string]$Data, [scriptblock]$Check, [switch]$RespectStop)
    $result = @{ Skipped = ""; Added = 0; Known = 0; Bad = @(); Queued = 0; Stopped = $false }
    $jobs = Join-Path $Data "jobs"
    $result.Stopped = [bool](Test-Path -LiteralPath (Join-Path $jobs "STOP"))
    if ($RespectStop -and $result.Stopped) { $result.Skipped = "data\jobs\STOP exists"; return $result }
    if (-not (Test-Path -LiteralPath (Join-Path $Data "sleeper-big"))) {
        $result.Skipped = "data\sleeper-big (the training drafts) is not in this clone, so nothing was queued"
        return $result
    }
    if (-not (Test-Path -LiteralPath $JobsSource)) { $result.Skipped = "no job files at $JobsSource"; return $result }
    $queue = Join-Path $jobs "queue"
    New-Item -ItemType Directory -Force -Path $queue | Out-Null
    $files = @(Get-ChildItem -LiteralPath $JobsSource -Filter "*.json" | Sort-Object Name)
    $when = (Get-Date).AddMinutes(-10)
    foreach ($file in $files) {
        try {
            $job = Get-Content -Raw -LiteralPath $file.FullName | ConvertFrom-Json
            $id = [string]$job.id
            if (-not $id) { throw "no id" }
        } catch {
            $result.Bad += "$($file.Name) (not a job file: $($_.Exception.Message))"
            continue
        }
        $out = ""
        if ($job.PSObject.Properties["args"] -and $job.args -and $job.args.PSObject.Properties["out"]) { $out = [string]$job.args.out }
        $seen = @("queue", "running", "done", "failed", "rejected", "superseded") |
            Where-Object { Test-Path -LiteralPath (Join-Path (Join-Path $jobs $_) "$id.json") }
        if (@($seen).Count -gt 0 -or
            (Test-Path -LiteralPath (Join-Path (Join-Path $jobs "results") $id)) -or
            ($out -and (Test-Path -LiteralPath (Join-Path $Data $out)))) {
            $result.Known++
            continue
        }
        $verdict = & $Check $file.FullName
        if ($verdict.Code -ne 0) { $result.Bad += "$id ($("$($verdict.Err)".Trim()))"; continue }
        # The runner takes the oldest first, and only files that have stopped changing.
        $target = Join-Path $queue "$id.json"
        Copy-Item -LiteralPath $file.FullName -Destination "$target.tmp"
        $when = $when.AddSeconds(1)
        (Get-Item -LiteralPath "$target.tmp").LastWriteTime = $when
        Move-Item -LiteralPath "$target.tmp" -Destination $target
        $result.Added++
    }
    $result.Queued = @(Get-ChildItem -LiteralPath $queue -Filter "*.json").Count
    return $result
}

function Test-ExeStarts([string]$Exe, [string[]]$Arguments, [int]$Seconds = 60) {
    # True when the program runs to the end with exit code 0 within the time limit.
    try {
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = $Exe
        $start.Arguments = (@($Arguments | ForEach-Object { '"' + $_ + '"' }) -join " ")
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $process = [Diagnostics.Process]::Start($start)
        $null = $process.StandardOutput.ReadToEndAsync()
        $null = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($Seconds * 1000)) {
            try { $process.Kill() } catch { Write-Verbose "already gone" }
            return $false
        }
        return ($process.ExitCode -eq 0)
    } catch {
        return $false
    }
}

function Find-VenvExe([string]$Root) {
    foreach ($relative in @("backend\.venv\Scripts\ontheclock.exe", "backend/.venv/bin/ontheclock")) {
        $candidate = Join-Path $Root $relative
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    return ""
}

function Resolve-OntheclockExe {
    <#
    The ontheclock program a daily task runs: the job runner's copy of the code first
    (always the latest main), the owner's clone second. The runner copy can be in the
    middle of an install, so its program must start (-ProbeArguments, which change
    nothing); if it doesn't, the clone's is used and the log line says so. Returns "" when
    neither exists.
    #>
    param([string]$RepoRoot, [string]$RunnerCheckout, [string[]]$ProbeArguments, [scriptblock]$OnLog, [int]$ProbeSeconds = 60)
    $say = { param([string]$Text) try { & $OnLog $Text } catch { Write-Verbose "log failed" } }
    $clone = Find-VenvExe $RepoRoot
    $runner = Find-VenvExe $RunnerCheckout
    if ($runner) {
        if (Test-ExeStarts $runner $ProbeArguments $ProbeSeconds) { return $runner }
        & $say "the job runner's copy of ontheclock ($runner) does not start (it may be mid-install); using the clone's instead"
        return $clone
    }
    if ($clone) { & $say "no job runner copy of the backend yet; using the clone's ontheclock" }
    return $clone
}

function Invoke-ExeToLog([string]$Exe, [string[]]$Arguments, [string]$LogFile, [string]$WorkDir) {
    # Runs a program and appends everything it printed to a log file (UTF-8); returns its exit code.
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $Exe
    $start.Arguments = (@($Arguments | ForEach-Object { '"' + $_.TrimEnd("\") + '"' }) -join " ")
    $start.WorkingDirectory = $WorkDir
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $process = [Diagnostics.Process]::Start($start)
    $out = $process.StandardOutput.ReadToEndAsync()
    $err = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    New-Item -ItemType Directory -Force -Path (Split-Path $LogFile -Parent) | Out-Null
    $text = "$($out.Result)$($err.Result)"
    if ($text) { Add-Content -LiteralPath $LogFile -Value $text.TrimEnd() -Encoding UTF8 }
    return $process.ExitCode
}
