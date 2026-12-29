<#
.SYNOPSIS
Shows, registers or removes the Windows task that puts newly trained models on the
deployed server when a Claude session asks for it (docs/DEPLOY.md, "New models without a
deploy").

.DESCRIPTION
Every 15 minutes while you are signed in (and at sign-in), the task looks in
data\promote for request files. Each names one models folder in data\ (for example
data\models-big-2026). If there are any, it runs

    ontheclock admin models promote --data <repo>\data --server <server>

which checks each request and the folder (it must load here), skips a folder the server
already has, and uploads the rest. The server loads the upload before switching to it
and keeps the folder it replaced, so `ontheclock admin models rollback` undoes it.
Results go to data\promote\done\<id>.json and data\promote\task.log. With no request
the task exits at once without starting Python, except once an hour when an earlier
send is remembered (data\promote\state\last-sent.json, written after each send that
worked): then it runs

    ontheclock admin models resend --data <repo>\data --server <server>

which asks the server's /healthz and, only if the server says its models are missing (it
started again on an empty disk), no draft is under way, the remembered folder is
unchanged and no try was made today, sends that folder again. Nothing remembered yet:
once a day a line in task.log says which request file to write once.

The upload uses its own token, ONTHECLOCK_MODELS_TOKEN, which can replace models and
nothing else (no accounts, no drafts). Register makes it once: it sets it on the Railway
service with the Railway CLI (through stdin, never on a command line; Railway restarts
the server once to pick it up) and keeps a copy here encrypted for your Windows user
only (DPAPI) in %USERPROFILE%\.ontheclock\models_token.dpapi. Nothing is printed, nothing
goes into the repository, and the token never leaves this PC except to the server.

Run Register from your repository folder that is linked to Railway (`railway link`).
Nothing is installed and nothing is paid for. The task runs as you, only while you are
signed in, one at a time, and is stopped after 30 minutes.

.EXAMPLE
.\deploy\model-promote-task.ps1                     # show what would be registered (changes nothing)
.\deploy\model-promote-task.ps1 -Action Register    # make the token, register the task (or update it)
.\deploy\model-promote-task.ps1 -Action RunNow      # act on the requests now and print what happened
.\deploy\model-promote-task.ps1 -Action Unregister  # remove the task (the token stays; -Action ForgetToken removes it)
#>
[CmdletBinding()]
param(
    [ValidateSet("Show", "Register", "Unregister", "RunNow", "Run", "ForgetToken")]
    [string]$Action = "Show",
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [ValidatePattern('^https://[A-Za-z0-9.-]+(:\d+)?/?$')]
    [string]$Server = "https://ontheclock-production.up.railway.app",
    # The Railway service that gets ONTHECLOCK_MODELS_TOKEN.
    [string]$Service = "OnTheClock",
    # Make a new token even if one is kept here (the old one stops working on the server).
    [switch]$NewToken,
    [string]$TaskName = "OnTheClock model promote",
    [string]$TokenFile = (Join-Path ([Environment]::GetFolderPath("UserProfile")) ".ontheclock\models_token.dpapi"),
    # The job runner's checkout (deploy/job-runner-task.ps1), whose code follows main.
    # Its Python is used when it exists, else the repository's own backend\.venv.
    [string]$RunnerCheckout = (Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "OnTheClock\job-runner")
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot "pc-tasks-lib.ps1")

$data = Join-Path $RepoRoot "data"
$inbox = Join-Path $data "promote"
$log = Join-Path $inbox "task.log"
$scriptPath = $MyInvocation.MyCommand.Path
$runMinutes = 20
$state = Join-Path $inbox "state"            # not *.json in $inbox itself: those are requests
$lastSent = Join-Path $state "last-sent.json"
$resendStamp = Join-Path $state "resend-checked.txt"
$noMemoryStamp = Join-Path $state "no-memory-noted.txt"
$resendEveryMinutes = 60

function Assert-Windows {
    # Windows PowerShell 5.1 (Desktop) has no $IsWindows, and StrictMode throws on
    # reading it, so the edition is tested first and $IsWindows only read on Core.
    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        throw "Scheduled tasks and DPAPI need Windows; use -Action Show to see what would be registered."
    }
}

function Get-Python {
    # The runner's checkout follows main; fall back to the repository's own venv.
    foreach ($root in @($RunnerCheckout, $RepoRoot)) {
        foreach ($relative in @("backend\.venv\Scripts\python.exe", "backend/.venv/bin/python")) {
            $candidate = Join-Path $root $relative
            if (Test-Path $candidate -PathType Leaf) { return $candidate }
        }
    }
    throw "No backend\.venv found in ${RunnerCheckout} or ${RepoRoot}: set up the backend first (see backend\README.md)."
}

function Get-PendingRequests {
    if (-not (Test-Path $inbox -PathType Container)) { return @() }
    return @(Get-ChildItem -Path $inbox -Filter "*.json" -File)
}

function Test-Due([string]$Stamp, [double]$Minutes) {
    # True when the stamp file is missing or was written $Minutes or more ago.
    if (-not (Test-Path $Stamp -PathType Leaf)) { return $true }
    return ((Get-Date) - (Get-Item $Stamp).LastWriteTime).TotalMinutes -ge $Minutes
}

function Set-Stamp([string]$Stamp) {
    New-Item -ItemType Directory -Force -Path (Split-Path $Stamp -Parent) | Out-Null
    Set-Content -Path $Stamp -Value (Get-Date).ToString("o") -Encoding ASCII
}

function New-ModelsToken {
    # 32 random bytes, base64url: 43 characters (the server wants at least 32).
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

function Save-ModelsToken([string]$Token) {
    # DPAPI, current user: only this Windows user on this PC can read it back.
    $folder = Split-Path $TokenFile -Parent
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $secure = ConvertTo-SecureString -String $Token -AsPlainText -Force
    Set-Content -Path $TokenFile -Value (ConvertFrom-SecureString -SecureString $secure) -Encoding ASCII
}

function Read-ModelsToken {
    if (-not (Test-Path $TokenFile -PathType Leaf)) {
        throw "No models token is kept here ($TokenFile): run -Action Register."
    }
    $secure = ConvertTo-SecureString -String ((Get-Content -Path $TokenFile -Raw).Trim())
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

function Set-RailwayToken([string]$Token) {
    # Through stdin: never on a command line, where it could be logged. Railway trims
    # the line ending and restarts the service once to pick the variable up.
    if (-not (Get-Command railway -ErrorAction SilentlyContinue)) {
        throw "The Railway CLI is not installed (docs\DEPLOY.md, step 1)."
    }
    Push-Location $RepoRoot
    try {
        $ErrorActionPreference = "Continue"  # 5.1: a native stderr line is not an error
        # Windows PowerShell 5.1 pipes text to programs with a byte-order mark first,
        # which became part of the stored token (the server now drops it too).
        $OutputEncoding = New-Object System.Text.UTF8Encoding $false
        $Token | railway variable set ONTHECLOCK_MODELS_TOKEN --stdin --service $Service 2>&1 |
            ForEach-Object { "$_" } | Where-Object { $_ -notmatch [regex]::Escape($Token) } | Write-Host
        if ($LASTEXITCODE -ne 0) {
            throw "railway variable set failed (exit $LASTEXITCODE). Is this folder linked (``railway link``)? Nothing was kept here."
        }
    }
    finally { Pop-Location }
}

function Invoke-Promote {
    # Runs the promote command with the token in its environment only, appends what it
    # printed to the log, and returns its exit code. Bounded: killed after $runMinutes.
    param([string]$Token, [string]$Python, [ValidateSet("promote", "resend")][string]$Command = "promote")
    New-Item -ItemType Directory -Force -Path $inbox | Out-Null
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $Python
    # One quoted string (Windows PowerShell 5.1's .NET has no ArgumentList). No word
    # holds a double quote: the server is checked by the parameter's pattern, and a
    # Windows path can't contain one.
    $words = @("-I", "-m", "ontheclock.cli", "admin", "models", $Command, "--data", $data, "--server", $Server)
    $start.Arguments = ($words | ForEach-Object { '"' + $_.TrimEnd("\") + '"' }) -join " "
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.EnvironmentVariables["ONTHECLOCK_MODELS_TOKEN"] = $Token
    $start.EnvironmentVariables.Remove("ONTHECLOCK_ADMIN_TOKEN")
    $process = [Diagnostics.Process]::Start($start)
    $out = $process.StandardOutput.ReadToEndAsync()
    $err = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit([int]($runMinutes * 60 * 1000))) {
        # The whole tree where .NET can (PowerShell 7); Windows PowerShell 5.1 has only
        # Kill(): the workers replaying drafts (model_replay.py) then end by themselves,
        # since the replay stops long before this.
        try { $process.Kill($true) } catch { $process.Kill() }
        [void]$process.WaitForExit(10000)
        $code = 124
    }
    else { $code = $process.ExitCode }
    # Bounded too: a stray child could hold the pipes open.
    $text = ""
    foreach ($stream in @($out, $err)) {
        if ($stream.Wait(10000)) { $text += $stream.Result }
    }
    $stamp = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    $text = $text.Replace($Token, "<token>")
    Add-Content -Path $log -Value "--- $stamp exit $code`n$($text.TrimEnd())" -Encoding UTF8
    return $code
}

function Show-Plan {
    Write-Output "Task:     $TaskName"
    Write-Output "Runs:     every 15 minutes and at sign-in, as $([Environment]::UserName), while signed in"
    Write-Output "Does:     if $inbox holds request files: ontheclock admin models promote --data `"$data`" --server $Server"
    Write-Output "          once an hour, if a send is remembered: ontheclock admin models resend --data `"$data`" --server $Server"
    Write-Output "Token:    ONTHECLOCK_MODELS_TOKEN, kept encrypted for you at $TokenFile"
    Write-Output "Command:  wscript.exe //B //Nologo `"$(Join-Path $PSScriptRoot 'hidden-launch.vbs')`" powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$scriptPath`" -Action Run ..."
    Write-Output "Log:      $log"
    Write-Output "Nothing was changed. Use -Action Register to register it."
}

function Register-PromoteTask {
    Assert-Windows
    $null = Get-Python
    if ($NewToken -or -not (Test-Path $TokenFile -PathType Leaf)) {
        $token = New-ModelsToken
        Set-RailwayToken $token
        Save-ModelsToken $token
        Write-Output "Made a new models token: set on the Railway service '$Service' and kept encrypted at $TokenFile."
    }
    else {
        $null = Read-ModelsToken  # it must still be readable by this user
        Write-Output "Keeping the models token at $TokenFile (-NewToken makes another)."
    }
    New-Item -ItemType Directory -Force -Path $inbox | Out-Null
    $arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$scriptPath`" -Action Run -RepoRoot `"$RepoRoot`" -Server $Server"
    $taskAction = New-ScheduledTaskAction -Execute "wscript.exe" -Argument ("//B //Nologo `"" + (Join-Path $PSScriptRoot "hidden-launch.vbs") + "`" powershell.exe " + $arguments) -WorkingDirectory $RepoRoot
    $every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration (New-TimeSpan -Days 3650)
    $logon = New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
    $settings = New-ScheduledTaskSettingsSet `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
        -DontStopOnIdleEnd
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger @($every, $logon) `
        -Settings $settings -Principal $principal -Force | Out-Null
    Clear-TaskRemoved $RepoRoot $TaskName
    Write-Output "Registered '$TaskName': every 15 minutes and at sign-in. Requests go in $inbox; results in $inbox\done and $log."
}

function Invoke-Run([switch]$Print) {
    # What the task runs; returns only the exit code. No request and nothing due: done,
    # without starting Python or reading the token.
    $pending = @(Get-PendingRequests)
    if ($pending.Count -eq 0) {
        if (Test-Path $lastSent -PathType Leaf) {
            # A send is remembered: once an hour, ask whether the server lost its models.
            # The stamp is written first, so a failed run waits an hour too.
            if (-not (Test-Due $resendStamp $resendEveryMinutes)) {
                if ($Print) { Write-Host "No promote requests in $inbox; the server was checked less than an hour ago." }
                return 0
            }
            Set-Stamp $resendStamp
            $code = Invoke-Promote -Token (Read-ModelsToken) -Python (Get-Python) -Command "resend"
            if ($Print) { Get-Content -Path $log -Tail 20 | Write-Host }
            return $code
        }
        if (Test-Due $noMemoryStamp (24 * 60)) {
            # Nothing remembered (first run since this was added): say what to run once,
            # at most once a day, without starting Python.
            Set-Stamp $noMemoryStamp
            New-Item -ItemType Directory -Force -Path $inbox | Out-Null
            Add-Content -Path $log -Encoding UTF8 -Value ("--- " + (Get-Date).ToString("yyyy-MM-dd HH:mm:ss") +
                "`nno models send is remembered here, so a server that lost its models can't be refilled. " +
                "To start remembering, once: Set-Content `"$inbox\again.json`" " +
                "'{`"id`": `"again`", `"models`": `"models-<name>`"}' " +
                "(the models folder the server uses now; the next task run sees it is already live and remembers it)")
        }
        if ($Print) { Write-Host "No promote requests in $inbox." }
        return 0
    }
    $code = Invoke-Promote -Token (Read-ModelsToken) -Python (Get-Python)
    if ($Print) { Get-Content -Path $log -Tail 20 | Write-Host }
    return $code
}

# Dot-sourced (the tests): define the functions, run nothing.
if ($MyInvocation.InvocationName -eq ".") { return }

switch ($Action) {
    "Show" { Show-Plan }
    "Register" { Register-PromoteTask }
    "Unregister" {
        Assert-Windows
        Set-TaskRemoved $RepoRoot $TaskName  # the job runner's tick leaves it removed
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "Removed '$TaskName'. The token is still kept at $TokenFile (-Action ForgetToken removes it)."
        }
        else { Write-Output "No task named '$TaskName'; nothing to remove." }
    }
    "ForgetToken" {
        Remove-Item -Path $TokenFile -Force -ErrorAction SilentlyContinue
        Write-Output "Removed $TokenFile. It still works on the server until replaced: remove ONTHECLOCK_MODELS_TOKEN in Railway, or run Register -NewToken."
    }
    "RunNow" { exit (Invoke-Run -Print) }
    "Run" { exit (Invoke-Run) }
}
