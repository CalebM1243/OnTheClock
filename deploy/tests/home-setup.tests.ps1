<#
.SYNOPSIS
Runs deploy/home-setup.ps1 against a stand-in clone (real git, a real origin) and stand-ins
for every other program, at a path with an apostrophe and a space. Changes nothing outside
a temporary folder. Runs under PowerShell on Linux and Windows PowerShell 5.1 in CI; on
Windows, npm and railway are .cmd files, as they are on a real PC. Exits 1 on any failure.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$deploy = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$shell = (Get-Process -Id $PID).Path
$onWindows = $PSVersionTable.PSEdition -ne "Core" -or $IsWindows
$script:failures = 0
function Check([bool]$Ok, [string]$Name) {
    if ($Ok) { Write-Output "ok   $Name" } else { Write-Output "FAIL $Name"; $script:failures++ }
}
function Invoke-Git([string]$Dir, [string[]]$Arguments) {
    $ErrorActionPreference = "Continue"
    $out = & git -C $Dir -c user.name=t -c user.email=t@example.invalid -c core.autocrlf=false @Arguments 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "git $($Arguments -join ' ') failed: $out" }
    return $out.Trim()
}
function Write-File([string]$Path, [string]$Text) {
    New-Item -ItemType Directory -Force -Path (Split-Path $Path -Parent) | Out-Null
    Set-Content -LiteralPath $Path -Value $Text -Encoding ASCII
}

# Every stand-in logs what it was asked to $HS_DIR\calls.log.
$log = 'Add-Content -LiteralPath (Join-Path $env:HS_DIR "calls.log") -Value'
$standIns = @{
    "ontheclock.ps1" = @"
$log "ontheclock `$args"
`$line = "`$args"
if (`$line -like "jobs status*") { if (`$env:HS_BUSY) { exit 3 }; exit 0 }
if (`$line -eq "admin new-secret") { "SECRETdatakey_0123456789012345678901234567"; exit 0 }
if (`$line -eq "admin new-secret --hex") { "abcdefabcdefabcdefabcdefabcdefabcdefabcdefabcdef"; exit 0 }
exit 0
"@
    "uv.ps1" = @"
$log "uv `$args"
if (`$env:HS_UV_SLEEP) { Start-Sleep -Seconds ([int]`$env:HS_UV_SLEEP) }
exit 0
"@
    "npm.ps1" = @"
$log "npm `$args"
if ("`$args" -eq "run build:extension") {
    New-Item -ItemType Directory -Force -Path dist/extension | Out-Null
    Set-Content -Path dist/extension/manifest.json -Value "{}"
}
exit 0
"@
    "railway.ps1" = @"
$log "railway `$args"
`$vars = Join-Path `$env:HS_DIR "vars"
if ("`$args" -like "variable list*") {
    if (`$env:HS_RAILWAY_GARBAGE) { "not json TOPSECRETVALUE"; exit 0 }
    `$all = @{ ONTHECLOCK_ADMIN_TOKEN = "TOPSECRETVALUE" }
    if (-not `$env:HS_WRONG_SERVICE) { `$all.ONTHECLOCK_ACCOUNTS_DB = "/data/a" }
    Get-ChildItem -LiteralPath `$vars | ForEach-Object { `$all[`$_.Name] = "TOPSECRETVALUE" }
    `$all | ConvertTo-Json
    exit 0
}
# The value arrives on stdin: keep the exact bytes.
`$bytes = New-Object IO.MemoryStream
[Console]::OpenStandardInput().CopyTo(`$bytes)
[IO.File]::WriteAllBytes((Join-Path `$vars `$args[2]), `$bytes.ToArray())
exit 0
"@
    "probe.ps1" = @'
param([string]$Name)
if (Test-Path -LiteralPath (Join-Path $env:HS_DIR "tasks/$Name")) { "yes" }
'@
}
$taskStandIns = @{
    "job-runner-task.ps1" = @("OnTheClock job runner")
    "model-promote-task.ps1" = @("OnTheClock model promote")
    "captures-task.ps1" = @("OnTheClock captures copy")
    "snapshot-task.ps1" = @("OnTheClock Sleeper snapshot")
    "news-task.ps1" = @("OnTheClock news evidence")
}

$base = Join-Path ([IO.Path]::GetTempPath()) ("home-setup-" + [guid]::NewGuid().ToString("N").Substring(0, 8))

function New-World([string]$Name) {
    # An origin whose main is one commit ahead of the clone in "Caleb's repo".
    $w = @{ Dir = (Join-Path $base $Name) }
    $w.Source = Join-Path $w.Dir "source"
    $w.Origin = Join-Path $w.Dir "origin.git"
    $w.Repo = Join-Path $w.Dir "Caleb's repo"
    $w.State = Join-Path $w.Dir "state"
    $w.Tools = Join-Path $w.Dir "tools"
    New-Item -ItemType Directory -Force -Path $w.Source, (Join-Path $w.State "tasks"), (Join-Path $w.State "vars"), $w.Tools | Out-Null
    foreach ($file in $standIns.Keys) { Write-File (Join-Path $w.Tools $file) $standIns[$file] }
    foreach ($file in "npm", "railway") {
        Write-File (Join-Path $w.Tools "$file.cmd") "@echo off`r`n`"$shell`" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"%~dp0$file.ps1`" %*"
    }
    $dep = Join-Path $w.Source "deploy"
    New-Item -ItemType Directory -Force -Path $dep | Out-Null
    # The real home-setup.ps1 and setup-pc.ps1; the task scripts they call are stand-ins.
    Copy-Item -LiteralPath (Join-Path $deploy "home-setup.ps1"), (Join-Path $deploy "setup-pc.ps1") -Destination $dep
    # Made-up waiting jobs: deploy\pc-jobs itself is empty whenever nothing is waiting.
    New-Item -ItemType Directory -Force -Path (Join-Path $dep "pc-jobs") | Out-Null
    foreach ($name in $jobNames) {
        $id = [IO.Path]::GetFileNameWithoutExtension($name)
        Write-File (Join-Path $dep "pc-jobs/$name") ('{"id": "' + $id + '", "command": "predict train", "args": {"out": "models-' + $id + '"}}')
    }
    Copy-Item -LiteralPath (Join-Path $deploy "pc-tasks-lib.ps1"), (Join-Path $deploy "pc-tasks.json") -Destination $dep
    foreach ($file in $taskStandIns.Keys) {
        $names = ($taskStandIns[$file] | ForEach-Object { "'$_'" }) -join ", "
        Write-File (Join-Path $dep $file) @"
param([string]`$Action, [string]`$RepoRoot)
$log "$file `$Action"
if (`$env:HS_FAIL -eq "$file") { exit 7 }
foreach (`$n in $names) { Set-Content -LiteralPath (Join-Path `$env:HS_DIR "tasks/`$n") -Value x }
exit 0
"@
    }
    Write-File (Join-Path $w.Source "clients/package.json") "{}"
    Write-File (Join-Path $w.Source "backend/uv.lock") ""
    Write-File (Join-Path $w.Source ".gitignore") "data/`ndist/`n.venv/"
    Invoke-Git $w.Source @("init", "--quiet") | Out-Null
    Invoke-Git $w.Source @("checkout", "--quiet", "-b", "main") | Out-Null
    Invoke-Git $w.Source @("add", "-A") | Out-Null
    Invoke-Git $w.Source @("commit", "--quiet", "-m", "first") | Out-Null
    Invoke-Git $w.Dir @("clone", "--quiet", "--bare", $w.Source, $w.Origin) | Out-Null
    Invoke-Git $w.Dir @("clone", "--quiet", $w.Origin, $w.Repo) | Out-Null
    Invoke-Git $w.Repo @("config", "core.autocrlf", "false") | Out-Null
    Invoke-Git $w.Source @("remote", "add", "origin", $w.Origin) | Out-Null
    Add-Commit $w "clients/new.txt" "second"
    New-Item -ItemType Directory -Force -Path (Join-Path $w.Repo "data/sleeper-big"), (Join-Path $w.Repo "backend/.venv") | Out-Null
    return $w
}
function Add-Commit($w, [string]$File, [string]$Text) {
    Add-Content -LiteralPath (Join-Path $w.Source $File) -Value $Text
    Invoke-Git $w.Source @("add", "-A") | Out-Null
    Invoke-Git $w.Source @("commit", "--quiet", "-m", $Text) | Out-Null
    Invoke-Git $w.Source @("push", "--quiet", "origin", "main") | Out-Null
}
function Invoke-Setup($w, [string[]]$More = @("-RailwayKeys", "Set")) {
    $env:HS_DIR = $w.State
    $ext = "ps1"
    if ($onWindows) { $ext = "cmd" }
    $arguments = @(
        "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Join-Path $w.Repo "deploy/home-setup.ps1"),
        "-Ontheclock", (Join-Path $w.Tools "ontheclock.ps1"),
        "-Uv", (Join-Path $w.Tools "uv.ps1"),
        "-Npm", (Join-Path $w.Tools "npm.$ext"),
        "-Railway", (Join-Path $w.Tools "railway.$ext"),
        "-TaskProbe", (Join-Path $w.Tools "probe.ps1")) + $More
    $ErrorActionPreference = "Continue"
    $out = & $shell @arguments 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Get-Calls($w) {
    $file = Join-Path $w.State "calls.log"
    if (Test-Path -LiteralPath $file) { return (Get-Content -LiteralPath $file) -join "`n" }
    return ""
}
function Clear-Calls($w) { Remove-Item -LiteralPath (Join-Path $w.State "calls.log") -ErrorAction SilentlyContinue }
function Get-Queue($w) {
    $queue = Join-Path $w.Repo "data/jobs/queue"
    return @(Get-ChildItem -LiteralPath $queue -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | ForEach-Object { $_.Name })
}
$jobNames = @("a-job.json", "b-job.json")

try {
    # A first run does everything.
    $w = New-World "first"
    $r = Invoke-Setup $w
    Write-Output $r.Out
    $calls = Get-Calls $w
    Check ($r.Code -eq 0) "a first run succeeds (exit $($r.Code))"
    Check ((Invoke-Git $w.Repo @("rev-parse", "HEAD")) -eq (Invoke-Git $w.Source @("rev-parse", "HEAD"))) "the clone is brought to the latest main"
    Check ($calls -match "uv sync --frozen") "the backend is updated"
    Check ($calls -match "job-runner-task.ps1 Register" -and $calls -match "snapshot-task.ps1 Register" -and $calls -match "news-task.ps1 Register") "every task is registered"
    Check (Test-Path -LiteralPath (Join-Path $w.Repo "clients/dist/extension/manifest.json")) "the extension is built"
    Check (((Get-Queue $w) -join ",") -eq ($jobNames -join ",")) "the jobs are queued, oldest first in name order"
    Check (-not (Test-Path -LiteralPath (Join-Path $w.Repo "data/promote"))) "no model is asked onto the server"
    $keyFile = Join-Path $w.State "vars/ONTHECLOCK_DATA_KEY"
    Check ((Test-Path -LiteralPath $keyFile) -and ([IO.File]::ReadAllText($keyFile) -eq "SECRETdatakey_0123456789012345678901234567")) "the data key reaches Railway on stdin, byte for byte"
    Check (Test-Path -LiteralPath (Join-Path $w.State "vars/ONTHECLOCK_IMPORT_SALT")) "the import salt is set"
    Check ($calls -match "variable set ONTHECLOCK_DATA_KEY --stdin --service OnTheClock --skip-deploys") "the first key waits for the second"
    Check ($calls -notmatch "variable set ONTHECLOCK_IMPORT_SALT [^`n]*--skip-deploys") "so the server restarts once"
    Check ($r.Out -notmatch "SECRETdatakey|abcdefabcdef|TOPSECRETVALUE") "no key or variable value is printed"
    Check ($calls -notmatch "SECRETdatakey|abcdefabcdef") "no key is on a command line"
    $leaked = @(Get-ChildItem -Recurse -File -LiteralPath $w.Repo | Select-String -Pattern "SECRETdatakey|TOPSECRETVALUE" -List)
    Check ($leaked.Count -eq 0) "no key is kept in the clone"
    Check ($r.Out -match "Only you can do these" -and $r.Out -match "chrome://extensions" -and $r.Out -match "ESPN leagues") "it ends with what only the owner can do"
    Check ($r.Out -notmatch "Set the two Railway keys") "keys it set are not listed as a step"

    # A second run changes nothing twice.
    Clear-Calls $w
    $done = Join-Path $w.Repo "data/jobs/done"
    New-Item -ItemType Directory -Force -Path $done | Out-Null
    Move-Item -LiteralPath (Join-Path $w.Repo "data/jobs/queue/$($jobNames[0])") -Destination $done
    $r = Invoke-Setup $w
    $calls = Get-Calls $w
    Check ($r.Code -eq 0) "a second run succeeds (exit $($r.Code))"
    Check (@(Get-Queue $w).Count -eq ($jobNames.Count - 1)) "a job that ran is not queued again"
    Check ($calls -notmatch "variable set") "keys already set are left alone"
    Check ($calls -notmatch "npm ") "an extension already current is not rebuilt"

    # A busy job runner is not registered again.
    Clear-Calls $w
    $env:HS_BUSY = "1"
    $r = Invoke-Setup $w
    $env:HS_BUSY = $null
    $calls = Get-Calls $w
    Check ($r.Code -eq 0 -and $calls -notmatch "job-runner-task.ps1" -and $calls -match "snapshot-task.ps1 Register") "a busy job runner is left as it is, the other tasks registered"

    # A newer copy of the script takes over.
    Add-Commit $w "deploy/home-setup.ps1" "# a newer version"
    $r = Invoke-Setup $w
    Check ($r.Code -eq 0 -and $r.Out -match "This script was updated" -and $r.Out -match "Summary") "an update to the script itself is picked up"

    # Another branch: switched to main, the branch kept.
    $w = New-World "branch"
    Invoke-Git $w.Repo @("checkout", "--quiet", "-b", "my-fix") | Out-Null
    $r = Invoke-Setup $w @("-RailwayKeys", "Skip")
    Check ($r.Code -eq 0 -and (Invoke-Git $w.Repo @("rev-parse", "--abbrev-ref", "HEAD")) -eq "main") "another branch is left for main"
    Check ((Invoke-Git $w.Repo @("branch", "--list", "my-fix")) -match "my-fix") "and kept"
    Check ((Get-Calls $w) -notmatch "railway") "-RailwayKeys Skip never calls Railway"
    Check ($r.Out -match "Set the two Railway keys") "and lists the keys as a step"

    # A main that can't fast-forward: nothing else runs, nothing is lost.
    $w = New-World "diverged"
    Add-Content -LiteralPath (Join-Path $w.Repo "clients/package.json") -Value "mine"
    Invoke-Git $w.Repo @("commit", "--quiet", "-am", "mine") | Out-Null
    $mine = Invoke-Git $w.Repo @("rev-parse", "HEAD")
    $r = Invoke-Setup $w
    Check ($r.Code -eq 1 -and $r.Out -match "FAILED\s+Latest code") "a diverged main fails"
    Check ((Get-Calls $w) -eq "") "and nothing else runs"
    Check ((Invoke-Git $w.Repo @("rev-parse", "HEAD")) -eq $mine) "and the owner's commit stays"

    # One failing step: the rest still run, and the exit code says so.
    $w = New-World "fails"
    $env:HS_FAIL = "job-runner-task.ps1"
    $r = Invoke-Setup $w
    $env:HS_FAIL = $null
    Check ($r.Code -eq 1) "a failed step gives exit 1"
    Check ($r.Out -match "FAILED\s+PC tasks: setup-pc.ps1 failed \(exit code 1\)") "it names the step"
    Check ((Get-Calls $w) -match "news-task.ps1 Register" -and @(Get-Queue $w).Count -eq $jobNames.Count) "later steps still run"
    Check ($r.Out -match "FAILED\s+Scheduled tasks exist: missing: OnTheClock job runner") "the check finds the missing tasks"

    # A program that hangs is stopped.
    $w = New-World "hangs"
    $env:HS_UV_SLEEP = "300"
    $started = Get-Date
    $r = Invoke-Setup $w @("-RailwayKeys", "Skip", "-TimeLimitSeconds", "20")
    $env:HS_UV_SLEEP = $null
    Check ($r.Code -eq 1 -and $r.Out -match "uv sync failed \(exit code 124\)") "a hung program is stopped and reported"
    Check (((Get-Date) - $started).TotalSeconds -lt 150) "well before it would have ended"

    # Railway: an unreadable answer is not echoed; the wrong service is left alone; no
    # answer to the question sets nothing.
    $w = New-World "railway"
    $env:HS_RAILWAY_GARBAGE = "1"
    $r = Invoke-Setup $w
    $env:HS_RAILWAY_GARBAGE = $null
    Check ($r.Code -eq 1 -and $r.Out -notmatch "TOPSECRETVALUE" -and (Get-Calls $w) -notmatch "variable set") "an unreadable variable list is not printed and nothing is set"
    $env:HS_WRONG_SERVICE = "1"
    $r = Invoke-Setup $w
    $env:HS_WRONG_SERVICE = $null
    Check ($r.Code -eq 1 -and (Get-Calls $w) -notmatch "variable set") "a service that is not the server gets no keys"
    $r = Invoke-Setup $w @("-RailwayKeys", "Ask")
    Check ($r.Code -eq 0 -and (Get-Calls $w) -notmatch "variable set" -and $r.Out -match "Set the two Railway keys") "no answer sets nothing"

    # No training drafts: nothing queued.
    $w = New-World "nocorpus"
    Remove-Item -Recurse -LiteralPath (Join-Path $w.Repo "data/sleeper-big")
    $r = Invoke-Setup $w @("-RailwayKeys", "Skip")
    Check ($r.Code -eq 0 -and @(Get-Queue $w).Count -eq 0 -and $r.Out -match "skipped\s+Training jobs") "without the training drafts nothing is queued"
} finally {
    $env:HS_DIR = $null
    Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
}

if ($script:failures -gt 0) { Write-Output "$($script:failures) check(s) failed"; exit 1 }
Write-Output "all home-setup checks passed"
exit 0
