<#
.SYNOPSIS
Shows, registers or removes the daily Windows task that keeps dated copies of Sleeper's
season projections and ADP (docs/SNAPSHOTS.md).

.DESCRIPTION
The task runs, once a day at -At (local time):

    backend\.venv\Scripts\ontheclock.exe sleeper snapshot --out <repo>\data\snapshots

and appends what it printed to data\snapshots\task.log. The command itself only reaches
Sleeper between 1 July and 15 September and at most once per season per 20 hours, so the
task can stay registered all year: outside the window a run prints one line and exits.

Nothing is installed and nothing is paid for. The task runs as you, only while you are
signed in, never more than one at a time, is stopped after 30 minutes, and runs late if
the PC was off at -At.

.EXAMPLE
.\deploy\snapshot-task.ps1                     # show what would be registered (changes nothing)
.\deploy\snapshot-task.ps1 -Action Register    # register it (or update it)
.\deploy\snapshot-task.ps1 -Action RunNow      # run the command once, now, and print its output
.\deploy\snapshot-task.ps1 -Action Unregister  # remove it
#>
[CmdletBinding()]
param(
    [ValidateSet("Show", "Register", "Unregister", "RunNow")]
    [string]$Action = "Show",
    [ValidatePattern('^([01]\d|2[0-3]):[0-5]\d$')]
    [string]$At = "10:00",
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$TaskName = "OnTheClock Sleeper snapshot"
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$exe = Join-Path $RepoRoot "backend\.venv\Scripts\ontheclock.exe"
$out = Join-Path $RepoRoot "data\snapshots"
$log = Join-Path $out "task.log"
# cmd.exe runs it so that the output lands in the log; every path is quoted (the user
# folder may hold an apostrophe or a space).
$command = "`"$exe`" sleeper snapshot --out `"$out`" >> `"$log`" 2>&1"

function Assert-Windows {
    # Windows PowerShell 5.1 (Desktop) has no $IsWindows, and StrictMode throws on
    # reading it, so the edition is tested first and $IsWindows only read on Core.
    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        throw "Scheduled tasks need Windows; use -Action Show to see what would be registered."
    }
}

switch ($Action) {
    "Show" {
        Write-Output "Task:     $TaskName"
        Write-Output "Runs:     daily at $At (local time), as $([Environment]::UserName), while signed in"
        Write-Output "Command:  wscript.exe //B //Nologo `"$(Join-Path $PSScriptRoot 'hidden-launch.vbs')`" `"$(Join-Path $out 'snapshot-run.cmd')`"  (which runs: $command)"
        Write-Output "Folder:   $out (git-ignored; never commit it)"
        Write-Output "Nothing was changed. Use -Action Register to register it."
    }
    "Register" {
        Assert-Windows
        if (-not (Test-Path $exe)) {
            throw "$exe is missing: set up the backend first (see backend\README.md)."
        }
        New-Item -ItemType Directory -Force -Path $out | Out-Null
        # A .cmd file holds the command (quotes and redirection stay intact); wscript runs it with no window.
        $cmdFile = Join-Path $out "snapshot-run.cmd"
        if ($command -match '[^\x20-\x7E]') {
            throw "A path holds a character outside plain ASCII, which the launcher file cannot keep: $command"
        }
        Set-Content -Path $cmdFile -Value @("@echo off", $command) -Encoding ASCII
        $taskAction = New-ScheduledTaskAction -Execute "wscript.exe" -Argument ("//B //Nologo `"" + (Join-Path $PSScriptRoot "hidden-launch.vbs") + "`" `"$cmdFile`"") -WorkingDirectory $RepoRoot
        $trigger = New-ScheduledTaskTrigger -Daily -At $At
        $settings = New-ScheduledTaskSettingsSet `
            -StartWhenAvailable `
            -MultipleInstances IgnoreNew `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
            -DontStopOnIdleEnd
        $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger `
            -Settings $settings -Principal $principal -Force | Out-Null
        Write-Output "Registered '$TaskName': daily at $At. Output goes to $log."
    }
    "Unregister" {
        Assert-Windows
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "Removed '$TaskName'."
        } else {
            Write-Output "No task named '$TaskName'; nothing to remove."
        }
    }
    "RunNow" {
        if (-not (Test-Path $exe)) {
            throw "$exe is missing: set up the backend first (see backend\README.md)."
        }
        & $exe sleeper snapshot --out $out
        exit $LASTEXITCODE
    }
}
