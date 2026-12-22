# Checks deploy/setup-pc.ps1 against stand-in task scripts: order, arguments,
# stopping at the first failure, and refusing to start when a script is missing.
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$setup = Join-Path $PSScriptRoot ".." "setup-pc.ps1"
$failures = 0
function Check([string]$Name, [bool]$Ok) {
    if ($Ok) { Write-Output "ok   $Name" } else { Write-Output "FAIL $Name"; $script:failures++ }
}

function New-Stand-Ins([string]$Dir, [string]$Log, [string]$FailOn = "") {
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    foreach ($file in "job-runner-task.ps1", "model-promote-task.ps1", "captures-task.ps1", "snapshot-task.ps1") {
        $fail = if ($file -eq $FailOn) { "exit 3" } else { "exit 0" }
        @"
param([string]`$Action, [string]`$RepoRoot)
Add-Content -LiteralPath '$Log' -Value "$file `$Action `$RepoRoot"
$fail
"@ | Set-Content -LiteralPath (Join-Path $Dir $file)
    }
}

function Invoke-Setup([string[]]$Arguments) {
    $out = & pwsh -NoProfile -File $setup @Arguments 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("setup-pc-" + [guid]::NewGuid().ToString("N"))
try {
    # All three run, in order, with the same action and repo root.
    $dir = Join-Path $root "ok"; $log = Join-Path $root "ok.log"
    New-Stand-Ins $dir $log
    $r = Invoke-Setup @("-Action", "Register", "-RepoRoot", "C:\repo", "-ScriptDir", $dir)
    $lines = @(Get-Content -LiteralPath $log)
    Check "register exits 0" ($r.Code -eq 0)
    Check "register runs all four in order" (($lines -join "|") -eq
        "job-runner-task.ps1 Register C:\repo|model-promote-task.ps1 Register C:\repo|captures-task.ps1 Register C:\repo|snapshot-task.ps1 Register C:\repo")
    Check "register says all set" ($r.Out -match "All set: job runner, model promote, captures copy, Sleeper snapshot")

    # Show is the default and is passed through.
    Remove-Item -LiteralPath $log
    $r = Invoke-Setup @("-RepoRoot", "C:\repo", "-ScriptDir", $dir)
    $shown = @(Get-Content -LiteralPath $log)
    Check "show is the default" ($shown.Count -eq 4 -and @($shown | Where-Object { $_ -notmatch " Show " }).Count -eq 0)
    Check "show says nothing changed" ($r.Out -match "Nothing was changed")

    # A failure stops the rest and names what failed.
    $dir = Join-Path $root "fail"; $log = Join-Path $root "fail.log"
    New-Stand-Ins $dir $log "model-promote-task.ps1"
    $r = Invoke-Setup @("-Action", "Register", "-RepoRoot", "C:\repo", "-ScriptDir", $dir)
    $lines = @(Get-Content -LiteralPath $log)
    Check "failure exits 1" ($r.Code -eq 1)
    Check "failure stops before the snapshot task" ($lines.Count -eq 2)
    Check "failure names the task" ($r.Out -match "model promote task failed")
    Check "failure lists what was done" ($r.Out -match "Done before it: job runner")

    # A missing script changes nothing.
    $dir = Join-Path $root "missing"; $log = Join-Path $root "missing.log"
    New-Stand-Ins $dir $log
    Remove-Item -LiteralPath (Join-Path $dir "job-runner-task.ps1")
    $r = Invoke-Setup @("-Action", "Register", "-RepoRoot", "C:\repo", "-ScriptDir", $dir)
    Check "missing script exits 1" ($r.Code -eq 1)
    Check "missing script runs nothing" (-not (Test-Path -LiteralPath $log))
    Check "missing script is named" ($r.Out -match "job-runner-task.ps1")
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
}

if ($failures -gt 0) { Write-Output "$failures check(s) failed"; exit 1 }
Write-Output "all setup-pc checks passed"
exit 0
