<#
.SYNOPSIS
Runs deploy/job-runner-task.ps1 for real on Windows, as the scheduled task would, under
Windows PowerShell 5.1: makes the runner copy of -Ref (a worktree of this clone, at a
path with an apostrophe and a space), installs the backend into it, runs a queued job,
builds the extension into the clone's clients\dist\extension (and not again while
clients/ is unchanged), stands aside while another runner holds the queue (still building
the extension in a copy of its own when clients/ changed), and registers and removes the task.
CI only (it changes the machine); exits 1 on any failed check.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Ref
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$script = Join-Path $repo "deploy\job-runner-task.ps1"
$copy = Join-Path $env:RUNNER_TEMP "Caleb's runner"
$data = Join-Path $repo "data"
$log = Join-Path $data "logs\job-runner.log"
$taskName = "OnTheClock job runner CI"
$failures = New-Object System.Collections.Generic.List[string]
function Check($ok, [string]$what) {
    # Untyped: an array passed by mistake must fail the check, not end the script.
    $ok = ($ok -is [bool]) -and $ok
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}
function Invoke-Script([string[]]$arguments) {
    # A new Windows PowerShell, as the task starts it.
    # Its output goes to the console, so that only the exit code is returned.
    & powershell.exe -NoProfile -NonInteractive -File $script @arguments | Out-Host
    return $LASTEXITCODE
}
$common = @("-RepoRoot", $repo, "-Checkout", $copy, "-Branch", $Ref, "-RunnerHours", "0.01")

New-Item -ItemType Directory -Force -Path (Join-Path $data "sleeper"), (Join-Path $data "jobs\queue") | Out-Null
$job = Join-Path $data "jobs\queue\j1.json"
Set-Content -Path $job -Encoding ASCII -Value '{"id": "j1", "command": "predict stats", "args": {"corpus": "sleeper"}}'
(Get-Item $job).LastWriteTime = (Get-Date).AddMinutes(-5)

try {
    $code = Invoke-Script (@("-Action", "Tick") + $common)
    Check ($code -eq 0) "the first Tick sets up the copy and runs the runner (exit $code)"
    $python = Join-Path $copy "backend\.venv\Scripts\python.exe"
    Check (Test-Path $python) "the copy has its own venv"
    Check (Test-Path (Join-Path $data "jobs\failed\j1.json")) "the queued job ran (and failed, as it should on an empty corpus)"
    $output = Join-Path $data "jobs\results\j1\output.log"
    Check ((Test-Path $output) -and ((Get-Content -Raw $output) -match "no corpus shards")) "the job ran the real command"
    $head = (& git -C $copy rev-parse HEAD).Trim()
    $want = (& git -C $repo rev-parse "$Ref^{commit}").Trim()
    Check ($head -eq $want) "the copy is at the requested commit"
    Check ($null -eq (& git -C $repo status --porcelain --untracked-files=no)) "the working clone is untouched"
    $manifest = Join-Path $repo "clients\dist\extension\manifest.json"
    Check (Test-Path $manifest) "the extension was built into the folder Chrome loads"
    Check ((Get-Content -Raw $log) -match "extension updated in") "the log says so"

    $before = (Get-Content $log).Count
    $code = Invoke-Script (@("-Action", "Tick") + $common)
    $added = @(Get-Content $log | Select-Object -Skip $before)
    Check ($code -eq 0) "a second Tick runs the runner again (exit $code)"
    Check (@($added | Where-Object { $_ -match "building the extension|installing the backend" }).Count -eq 0) "and rebuilds nothing that did not change"

    # Another runner holds the queue: the Tick must leave everything alone, quietly.
    $before = (Get-Content $log).Count
    $holdScript = Join-Path $env:RUNNER_TEMP "hold-runner-lock.py"
    Set-Content -Path $holdScript -Encoding ASCII -Value @(
        "import sys, time",
        "from pathlib import Path",
        "from ontheclock.jobs.runner import _exclusive",
        "with _exclusive(Path(sys.argv[1]) / 'jobs' / 'runner.lock'):",
        "    time.sleep(900)")
    $holder = Start-Process -FilePath $python -PassThru -WindowStyle Hidden -ArgumentList @(
        "-I", "`"$holdScript`"", "`"$data`"")
    $busy = $false
    foreach ($i in 1..60) {
        & $python -I -m ontheclock.cli jobs status --data $data | Out-Null
        if ($LASTEXITCODE -eq 3) { $busy = $true; break }
        Start-Sleep -Milliseconds 500
    }
    Check $busy "jobs status sees the other runner"
    $started = Get-Date
    $code = Invoke-Script (@("-Action", "Tick") + $common)
    Check ($code -eq 0 -and ((Get-Date) - $started).TotalSeconds -lt 60) "a Tick while another runner runs returns at once"
    Check ((Get-Content $log).Count -eq $before) "and writes nothing to the log"
    # clients/ "changed" (the stamp of what is built is gone) while a runner started by
    # hand holds the queue and its copy: the extension is built in a copy of its own.
    $stamp = Join-Path $repo "clients\dist\ontheclock-build.txt"
    Check (Test-Path $stamp) "the build stamp sits beside the extension folder"
    Remove-Item $stamp
    $runnerHead = (& git -C $copy rev-parse HEAD).Trim()
    $code = Invoke-Script (@("-Action", "Tick") + $common)
    Check ($code -eq 0) "a Tick while another runner runs still keeps the extension current (exit $code)"
    Check ((Get-Content -Raw $log) -match "creating the extension copy") "it builds in the extension's own copy"
    Check ((Test-Path $stamp) -and (Test-Path $manifest)) "and the extension is back in the folder Chrome loads"
    Check ((& git -C $copy rev-parse HEAD).Trim() -eq $runnerHead) "the runner copy is left alone"
    Stop-Process -Id $holder.Id -Force

    $code = Invoke-Script (@("-Action", "Register", "-NoStart", "-TaskName", $taskName) + $common)
    Check ($code -eq 0) "Register works (exit $code)"
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Check ($null -ne $task) "the task is registered"
    if ($task) {
        Check (@($task.Triggers).Count -eq 2) "it starts at sign-in and on a repeat"
        Check ($task.Actions[0].Arguments -match "-Action Tick") "it runs the Tick action"
        Check ($task.Actions[0].Arguments.Contains("`"$copy\deploy\job-runner-task.ps1`"")) "it runs the script from the runner copy"
        Check ($task.Settings.MultipleInstances -eq "IgnoreNew") "never two at a time"
        Check ($task.Principal.RunLevel -eq "Limited") "without admin rights"
    }
    $status = (& powershell.exe -NoProfile -File $script -Action Status -TaskName $taskName -RepoRoot $repo -Checkout $copy | Out-String)
    Check ($status -match "runner: not running") "Status shows the queue"

    $code = Invoke-Script @("-Action", "Unregister", "-RemoveCheckout", "-TaskName", $taskName, "-RepoRoot", $repo, "-Checkout", $copy)
    Check ($code -eq 0) "Unregister works (exit $code)"
    Check ($null -eq (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)) "the task is gone"
    Check (-not (Test-Path $copy)) "the runner copy is gone"
    Check (-not (Test-Path "$copy-extension")) "and so is the extension's copy"
} finally {
    if (Test-Path $log) {
        Write-Output "----- job-runner.log (last 60 lines)"
        Get-Content -Tail 60 $log
    }
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
}

if ($failures.Count) { Write-Output "$($failures.Count) check(s) failed"; exit 1 }
Write-Output "all checks passed"
