<#
.SYNOPSIS
One command that sets up (or shows, or removes) every OnTheClock task on this PC.

.DESCRIPTION
Runs, in this order, each with the same -Action and -RepoRoot:

  1. deploy\job-runner-task.ps1   keeps the PC job queue running on the latest main and
                                  rebuilds the browser extension when clients/ changes,
                                  also while a long job runs;
  2. deploy\model-promote-task.ps1 uploads newly trained models to the server when a
                                  thread asks (Register also makes the models token, keeps
                                  it encrypted for you, and sets it on Railway once);
  3. deploy\captures-task.ps1     copies the server's in-season captures here daily
                                  (with the token the model promote task keeps);
  4. deploy\snapshot-task.ps1     takes the daily Sleeper snapshot.

The job runner goes first because the model promote task uses the runner's copy of
the code. Register stops at the first task that fails, says which, and leaves the
ones before it in place; running it again is safe, since each script updates its own
task. Show (the default) changes nothing. Each script can still be run on its own.

.EXAMPLE
.\deploy\setup-pc.ps1                     # show what would be set up (changes nothing)
.\deploy\setup-pc.ps1 -Action Register    # set everything up (run once, from the clone Railway is linked in)
.\deploy\setup-pc.ps1 -Action Unregister  # remove all four tasks
#>
[CmdletBinding()]
param(
    [ValidateSet("Show", "Register", "Unregister")]
    [string]$Action = "Show",
    [string]$RepoRoot = "",
    # Where the task scripts are; tests point this at stand-ins.
    [string]$ScriptDir = ""
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
# Set here, not as parameter defaults: Windows PowerShell 5.1 started with -File leaves
# $PSScriptRoot empty while it works out the defaults.
if (-not $ScriptDir) { $ScriptDir = $PSScriptRoot }
if (-not $RepoRoot) { $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path }

$tasks = @(
    @{ Name = "job runner"; File = "job-runner-task.ps1" },
    @{ Name = "model promote"; File = "model-promote-task.ps1" },
    @{ Name = "captures copy"; File = "captures-task.ps1" },
    @{ Name = "Sleeper snapshot"; File = "snapshot-task.ps1" }
)

$missing = @($tasks | Where-Object { -not (Test-Path -LiteralPath (Join-Path $ScriptDir $_.File)) })
if ($missing.Count -gt 0) {
    $names = ($missing | ForEach-Object { $_.File }) -join ", "
    Write-Error "Missing $names in $ScriptDir. Run git pull on main first; nothing was changed."
    exit 1
}

$done = @()
foreach ($task in $tasks) {
    Write-Output ""
    Write-Output "== $($task.Name) ($Action) =="
    $global:LASTEXITCODE = 0
    try {
        & (Join-Path $ScriptDir $task.File) -Action $Action -RepoRoot $RepoRoot
        if ($LASTEXITCODE -ne 0) { throw "exit code $LASTEXITCODE" }
    } catch {
        Write-Output ""
        if ($done.Count -gt 0) { Write-Output "Done before it: $($done -join ', ')." }
        Write-Error "The $($task.Name) task failed ($($_.Exception.Message)). Fix that and run this again; it is safe to repeat."
        exit 1
    }
    $done += $task.Name
}

Write-Output ""
switch ($Action) {
    "Show" { Write-Output "Nothing was changed. Use -Action Register to set all of it up." }
    "Register" { Write-Output "All set: $($done -join ', '). Nothing else to run by hand." }
    "Unregister" { Write-Output "Removed: $($done -join ', ')." }
}
exit 0
