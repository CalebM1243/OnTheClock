<#
.SYNOPSIS
Shows, registers or removes the daily Windows task that keeps the news layer's evidence
log: dated copies of free public sources (docs/PROJECTIONS.md, "The news layer's evidence").

.DESCRIPTION
The task runs, once a day at -At (local time):

    ontheclock news collect --out <repo>\data\news

and appends what it printed to data\news\task.log. The command reads each free source at
most once per 20 hours and only from the hosts the source names, so the task can stay
registered all year and a second run the same day costs nothing.

It runs the job runner's own copy of the code (always the latest main, kept current by
deploy\job-runner-task.ps1) and falls back to this clone's backend\.venv when the runner
copy's ontheclock does not start (it can be in the middle of an install); the log says
which one ran. The output folder is the same either way.

Nothing is installed and nothing is paid for. The task runs as you, only while you are
signed in, never more than one at a time, is stopped after 30 minutes, and runs late if
the PC was off at -At. -Action Unregister leaves a marker so that the job runner's tick
does not register it again; -Action Register by hand removes the marker.

.EXAMPLE
.\deploy\news-task.ps1                     # show what would be registered (changes nothing)
.\deploy\news-task.ps1 -Action Register    # register it (or update it)
.\deploy\news-task.ps1 -Action RunNow      # run the command once, now, and print its output
.\deploy\news-task.ps1 -Action Unregister  # remove it (and keep it removed)
#>
[CmdletBinding()]
param(
    [ValidateSet("Show", "Register", "Unregister", "RunNow", "Run")]
    [string]$Action = "Show",
    [ValidatePattern('^([01]\d|2[0-3]):[0-5]\d$')]
    [string]$At = "10:30",
    [string]$RepoRoot = "",
    [string]$TaskName = "OnTheClock news evidence",
    # The job runner's copy of the code (tests point this at stand-ins).
    [string]$RunnerCheckout = ""
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
# Set here, not as parameter defaults: Windows PowerShell 5.1 started with -File leaves
# $PSScriptRoot empty while it works out the defaults.
if (-not $RepoRoot) { $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path }
if (-not $RunnerCheckout) { $RunnerCheckout = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "OnTheClock\job-runner" }
$RepoRoot = $RepoRoot.TrimEnd("\", "/")
. (Join-Path $PSScriptRoot "pc-tasks-lib.ps1")

$out = Join-Path $RepoRoot "data\news"
$log = Join-Path $out "task.log"
$probe = @("news", "collect", "--help")
$scriptPath = Join-Path $PSScriptRoot "news-task.ps1"
$arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$scriptPath`" -Action Run -RepoRoot `"$RepoRoot`""

function Assert-Windows {
    # Windows PowerShell 5.1 (Desktop) has no $IsWindows, and StrictMode throws on
    # reading it, so the edition is tested first and $IsWindows only read on Core.
    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        throw "Scheduled tasks need Windows; use -Action Show to see what would be registered."
    }
}

function Write-TaskLog([string]$text) {
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    Add-Content -LiteralPath $log -Value ("{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text) -Encoding UTF8
}

function Get-Exe {
    $exe = Resolve-OntheclockExe -RepoRoot $RepoRoot -RunnerCheckout $RunnerCheckout -ProbeArguments $probe -OnLog { param($t) Write-TaskLog $t }
    if (-not $exe) {
        throw "ontheclock is missing: set up the backend first (see backend\README.md). Looked in $RunnerCheckout and $RepoRoot."
    }
    return $exe
}

switch ($Action) {
    "Show" {
        Write-Output "Task:     $TaskName"
        Write-Output "Runs:     daily at $At (local time), as $([Environment]::UserName), while signed in"
        Write-Output "Command:  wscript.exe //B //Nologo `"$(Join-Path $PSScriptRoot 'hidden-launch.vbs')`" powershell.exe $arguments"
        Write-Output "Which:    ontheclock news collect --out `"$out`", from the job runner's copy of the code ($RunnerCheckout), else this clone's"
        Write-Output "Folder:   $out (git-ignored; never commit it)"
        Write-Output "Nothing was changed. Use -Action Register to register it."
    }
    "Register" {
        Assert-Windows
        New-Item -ItemType Directory -Force -Path $out | Out-Null
        $taskAction = New-ScheduledTaskAction -Execute "wscript.exe" -Argument ("//B //Nologo `"" + (Join-Path $PSScriptRoot "hidden-launch.vbs") + "`" powershell.exe " + $arguments) -WorkingDirectory $RepoRoot
        $trigger = New-ScheduledTaskTrigger -Daily -At $At
        $settings = New-ScheduledTaskSettingsSet `
            -StartWhenAvailable `
            -MultipleInstances IgnoreNew `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
            -DontStopOnIdleEnd
        $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger `
            -Settings $settings -Principal $principal -Force | Out-Null
        Clear-TaskRemoved $RepoRoot $TaskName
        Write-Output "Registered '$TaskName': daily at $At. Output goes to $log."
    }
    "Unregister" {
        Assert-Windows
        Set-TaskRemoved $RepoRoot $TaskName
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "Removed '$TaskName'. It stays removed until you run this script with -Action Register."
        } else {
            Write-Output "No task named '$TaskName'; nothing to remove (it stays removed until -Action Register)."
        }
    }
    "RunNow" {
        $exe = Get-Exe
        & $exe news collect --out $out
        exit $LASTEXITCODE
    }
    "Run" {
        # What the task runs: the output is appended to the log.
        try { $exe = Get-Exe } catch { Write-TaskLog $_.Exception.Message; exit 1 }
        Write-TaskLog "running $exe"
        exit (Invoke-ExeToLog $exe @("news", "collect", "--out", $out) $log $RepoRoot)
    }
}
