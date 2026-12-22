<#
.SYNOPSIS
Static checks that every scheduled task registers through the hidden launcher, so no
console window opens when it fires. Runs in CI on Linux; exits 1 on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$deploy = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}

$vbs = Join-Path $deploy "hidden-launch.vbs"
Check (Test-Path $vbs) "the launcher exists"
$vbsText = Get-Content -Raw $vbs
Check ($vbsText -match "\.Run\(line, 0, True\)") "the launcher hides the window (style 0) and waits"
Check ($vbsText -match "WScript\.Quit code") "the launcher passes on the exit code"

foreach ($name in "job-runner-task.ps1", "model-promote-task.ps1", "captures-task.ps1", "snapshot-task.ps1") {
    $lines = @(Get-Content (Join-Path $deploy $name) | Where-Object { $_ -match "New-ScheduledTaskAction" })
    Check ($lines.Count -eq 1) "$name registers one action"
    foreach ($line in $lines) {
        Check ($line -match '-Execute "wscript\.exe"') "$name runs through wscript.exe"
        Check ($line -match "//B" -and $line -match "hidden-launch\.vbs") "$name uses the hidden launcher"
        Check ($line -notmatch '-Execute "(powershell|cmd)\.exe"') "$name never starts a console program directly"
    }
}
if ($failures.Count -gt 0) { exit 1 }
