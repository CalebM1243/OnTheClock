<#
.SYNOPSIS
Runs deploy/hidden-launch.vbs for real on Windows: the exit code passes through, an
argument with a space arrives whole, and a program that cannot start exits 1 and is
logged. CI only; exits 1 on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$vbs = (Resolve-Path (Join-Path $PSScriptRoot "..\hidden-launch.vbs")).Path
$work = Join-Path $env:RUNNER_TEMP "Caleb's launcher"
New-Item -ItemType Directory -Force -Path $work | Out-Null
$failures = New-Object System.Collections.Generic.List[string]
function Check($ok, [string]$what) {
    $ok = ($ok -is [bool]) -and $ok
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}
function Invoke-Launcher([string[]]$arguments) {
    $p = Start-Process -FilePath "wscript.exe" -ArgumentList (@("//B", "//Nologo", "`"$vbs`"") + $arguments) -Wait -PassThru
    return $p.ExitCode
}
$env:HIDDEN_LAUNCH_LOG = Join-Path $work "launch.log"

Check ((Invoke-Launcher @("cmd.exe", "/c", "exit", "7")) -eq 7) "the exit code of the command is passed on"
Check ((Invoke-Launcher @("cmd.exe", "/c", "exit", "0")) -eq 0) "success is exit 0"

$cmd = Join-Path $work "write args.cmd"
$out = Join-Path $work "got.txt"
Set-Content -Path $cmd -Value @("@echo off", "echo %~1> `"$out`"") -Encoding ASCII
$code = Invoke-Launcher @("`"$cmd`"", "`"two words`"")
Check ($code -eq 0) "a .cmd file with a spaced path starts"
Check ((Test-Path $out) -and ((Get-Content $out -Raw).Trim() -eq "two words")) "an argument with a space arrives whole"

$missing = Invoke-Launcher @("`"$work\no such program.exe`"")
Check ($missing -ne 0) "a program that does not exist exits nonzero (exit $missing)"
Check ((Test-Path $env:HIDDEN_LAUNCH_LOG) -and ((Get-Content $env:HIDDEN_LAUNCH_LOG -Raw) -match "could not start")) "the failure is logged"

if ($failures.Count) { Write-Output "$($failures.Count) check(s) failed"; exit 1 }
Write-Output "all checks passed"
