<#
.SYNOPSIS
Shows, registers or removes the daily Windows task that copies the server's in-season
captures to this PC (docs/CAPTURES.md, "Getting the files").

.DESCRIPTION
Once a day at -At (local time), and late if the PC was off then, the task runs

    ontheclock admin captures pull --out <repo>\data\server-captures --server <server>

which fetches only what is new, checks it against the server's hash chain before keeping
it, and never changes what is already held. It also copies the files that exist nowhere
else (ESPN's weekly numbers and draft lists into espn-numbers\, the Wednesday forecast's
dated files into wednesday\), and at the end tells the server the copy is done. If that
stops for over 14 days (August to January) the captures-health check fails and emails the
owner: turn the PC on for an hour, or run -Action RunNow. What it printed goes to
data\server-captures\task.log, a few lines a run (under 100 KB a year); delete it any
time.

It reads with the models token that deploy\model-promote-task.ps1 -Action Register keeps
encrypted for your Windows user (DPAPI) in %USERPROFILE%\.ontheclock\models_token.dpapi,
so register that task first (deploy\setup-pc.ps1 does both in order). The token reaches
the command through its environment only: never a command line or the log.

Nothing is installed and nothing is paid for. The task runs as you, only while you are
signed in, one at a time, and is stopped after 45 minutes.

.EXAMPLE
.\deploy\captures-task.ps1                     # show what would be registered (changes nothing)
.\deploy\captures-task.ps1 -Action Register    # register it (or update it)
.\deploy\captures-task.ps1 -Action RunNow      # copy what is new now and print what happened
.\deploy\captures-task.ps1 -Action Unregister  # remove it (the copy stays)
.\deploy\captures-task.ps1 -Action RunNow -NewRecord  # ONLY if the server lost its disk (see below)

A server that lost its disk starts a new record, and the pull then refuses it every day
("fewer than ... known here", exit 1) while still copying the ESPN numbers and Wednesday
files. If, and only if, you know the server's disk was lost, run once by hand with
-NewRecord: it keeps the old copy as data\server-captures\before-<date>\ (still readable
and checkable) and starts a new copy of the server's new record beside it. The daily task
never does this by itself: a record that was cut is exactly what the check must catch.
(Better, while the new server is still empty: put the old copy back on it; docs\DEPLOY.md.)
#>
[CmdletBinding()]
param(
    [ValidateSet("Show", "Register", "Unregister", "RunNow", "Run")]
    [string]$Action = "Show",
    [ValidatePattern('^([01]\d|2[0-3]):[0-5]\d$')]
    [string]$At = "11:00",
    # Only with -Action RunNow, only after the server lost its disk: close the held copy
    # as before-<date>\ and start a new one. The scheduled task never passes it.
    [switch]$NewRecord,
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [ValidatePattern('^https://[A-Za-z0-9.-]+(:\d+)?/?$')]
    [string]$Server = "https://ontheclock-production.up.railway.app",
    [string]$TaskName = "OnTheClock captures copy",
    [string]$TokenFile = (Join-Path ([Environment]::GetFolderPath("UserProfile")) ".ontheclock\models_token.dpapi"),
    # The job runner's checkout (deploy/job-runner-task.ps1), whose code follows main.
    # Its Python is used when it exists, else the repository's own backend\.venv.
    [string]$RunnerCheckout = (Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "OnTheClock\job-runner")
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot "pc-tasks-lib.ps1")

$out = Join-Path (Join-Path $RepoRoot "data") "server-captures"
$log = Join-Path $out "task.log"
$scriptPath = $MyInvocation.MyCommand.Path
$runMinutes = 35  # the command stops itself after 30

function Assert-Windows {
    # Windows PowerShell 5.1 (Desktop) has no $IsWindows, and StrictMode throws on
    # reading it, so the edition is tested first and $IsWindows only read on Core.
    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        throw "Scheduled tasks and DPAPI need Windows; use -Action Show to see what would be registered."
    }
}

function Get-Python {
    foreach ($root in @($RunnerCheckout, $RepoRoot)) {
        foreach ($relative in @("backend\.venv\Scripts\python.exe", "backend/.venv/bin/python")) {
            $candidate = Join-Path $root $relative
            if (Test-Path $candidate -PathType Leaf) { return $candidate }
        }
    }
    throw "No backend\.venv found in ${RunnerCheckout} or ${RepoRoot}: set up the backend first (see backend\README.md)."
}

function Assert-Token([string]$Token) {
    # An empty one would also break hiding it in the log (Replace refuses "").
    if ([string]::IsNullOrWhiteSpace($Token)) {
        throw "The models token kept in $TokenFile is empty: run deploy\model-promote-task.ps1 -Action Register -NewToken."
    }
    return $Token
}

function Read-ModelsToken {
    if (-not (Test-Path $TokenFile -PathType Leaf)) {
        throw "No models token is kept here ($TokenFile): run deploy\model-promote-task.ps1 -Action Register first."
    }
    $secure = ConvertTo-SecureString -String ((Get-Content -Path $TokenFile -Raw).Trim())
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    return Assert-Token $token
}

function Invoke-Pull {
    # Runs the pull with the token in its environment only, appends what it printed to
    # the log, and returns its exit code. Bounded: killed after $runMinutes.
    param([string]$Token, [string]$Python, [switch]$NewRecord)
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $Python
    # One quoted string (Windows PowerShell 5.1's .NET has no ArgumentList). No word
    # holds a double quote: the server is checked by the parameter's pattern, and a
    # Windows path can't contain one.
    $words = @("-I", "-m", "ontheclock.cli", "admin", "captures", "pull", "--out", $out, "--server", $Server)
    if ($NewRecord) { $words += "--new-record" }
    $start.Arguments = ($words | ForEach-Object { '"' + $_.TrimEnd("\") + '"' }) -join " "
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.EnvironmentVariables["ONTHECLOCK_MODELS_TOKEN"] = $Token
    $start.EnvironmentVariables.Remove("ONTHECLOCK_ADMIN_TOKEN")
    $process = [Diagnostics.Process]::Start($start)
    $stdout = $process.StandardOutput.ReadToEndAsync()
    $stderr = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit([int]($runMinutes * 60 * 1000))) {
        try { $process.Kill($true) } catch { $process.Kill() }
        [void]$process.WaitForExit(10000)
        $code = 124
    }
    else { $code = $process.ExitCode }
    $text = ""
    foreach ($stream in @($stdout, $stderr)) {
        if ($stream.Wait(10000)) { $text += $stream.Result }
    }
    $stamp = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    $text = $text.Replace($Token, "<token>")
    Add-Content -Path $log -Value "--- $stamp exit $code`n$($text.TrimEnd())" -Encoding UTF8
    return $code
}

function Show-Plan {
    Write-Output "Task:     $TaskName"
    Write-Output "Runs:     daily at $At (local time), as $([Environment]::UserName), while signed in"
    Write-Output "Does:     ontheclock admin captures pull --out `"$out`" --server $Server"
    Write-Output "Token:    the models token kept encrypted for you at $TokenFile"
    Write-Output "Command:  wscript.exe //B //Nologo `"$(Join-Path $PSScriptRoot 'hidden-launch.vbs')`" powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$scriptPath`" -Action Run ..."
    Write-Output "Log:      $log"
    Write-Output "Nothing was changed. Use -Action Register to register it."
}

function Register-CapturesTask {
    Assert-Windows
    $null = Get-Python
    $null = Read-ModelsToken  # it must be there and readable by this user
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    $arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$scriptPath`" -Action Run -RepoRoot `"$RepoRoot`" -Server $Server"
    $taskAction = New-ScheduledTaskAction -Execute "wscript.exe" -Argument ("//B //Nologo `"" + (Join-Path $PSScriptRoot "hidden-launch.vbs") + "`" powershell.exe " + $arguments) -WorkingDirectory $RepoRoot
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 45) `
        -DontStopOnIdleEnd
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger `
        -Settings $settings -Principal $principal -Force | Out-Null
    Clear-TaskRemoved $RepoRoot $TaskName
    Write-Output "Registered '$TaskName': daily at $At. The copy goes in $out; output goes to $log."
}

function Invoke-Run([switch]$Print, [switch]$NewRecord) {
    $code = Invoke-Pull -Token (Read-ModelsToken) -Python (Get-Python) -NewRecord:$NewRecord
    if ($Print) { Get-Content -Path $log -Tail 5 | Write-Host }
    return $code
}

# Dot-sourced (the tests): define the functions, run nothing.
if ($MyInvocation.InvocationName -eq ".") { return }

if ($NewRecord -and $Action -ne "RunNow") {
    throw "-NewRecord works only with -Action RunNow, by hand, after the server lost its disk."
}

switch ($Action) {
    "Show" { Show-Plan }
    "Register" { Register-CapturesTask }
    "Unregister" {
        Assert-Windows
        Set-TaskRemoved $RepoRoot $TaskName  # the job runner's tick leaves it removed
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "Removed '$TaskName'. The copy stays in $out."
        }
        else { Write-Output "No task named '$TaskName'; nothing to remove." }
    }
    "RunNow" { exit (Invoke-Run -Print -NewRecord:$NewRecord) }
    "Run" { exit (Invoke-Run) }
}
