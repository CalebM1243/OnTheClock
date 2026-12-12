<#
.SYNOPSIS
Checks deploy/job-runner-task.ps1 without registering anything: -Action Show prints the
plan and changes nothing, bad values are refused, Register and Unregister stop off
Windows, and deploy/lock-constraints.py pins exactly the registry packages of a lock.
Runs in CI on Linux; exits 1 on any failed check. The real setup, a queued job and a
busy runner are checked on Windows by job-runner-task.windows.tests.ps1.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script = (Resolve-Path (Join-Path $PSScriptRoot "../job-runner-task.ps1")).Path
$helper = (Resolve-Path (Join-Path $PSScriptRoot "../lock-constraints.py")).Path
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}
function Refused([scriptblock]$call) {
    try { & $call | Out-Null; return $false } catch { return $true }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-runner-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$repo = Join-Path $root "Caleb's repo"
$copy = Join-Path $root "runner copy"
New-Item -ItemType Directory -Path $repo | Out-Null
try {
    $shown = (& $script -RepoRoot "$repo/" -Checkout "$copy/" -RunnerHours 0.5 -EveryMinutes 10 | Out-String)
    Check ($shown -match "every 10 minutes") "Show names how often it looks"
    Check ($shown.Contains("jobs run --data")) "Show names the runner command"
    Check ($shown.Contains("--max-hours 0.5")) "Show passes the runner hours"
    Check ($shown.Contains("-Action Tick")) "the task runs the Tick action"
    Check ($shown.Contains("-RepoRoot `"$repo`"")) "a path with an apostrophe stays whole and loses its trailing slash"
    Check ($shown.Contains("-Checkout `"$copy`"")) "the copy path loses its trailing slash"
    Check ($shown.Contains("rebuild the extension")) "Show names the extension rebuild"
    $quiet = (& $script -RepoRoot $repo -NoExtension | Out-String)
    Check (-not $quiet.Contains("rebuild the extension") -and $quiet.Contains("-NoExtension")) "-NoExtension leaves it out, in the task too"
    Check ($shown.Contains("Nothing was changed")) "Show says it changed nothing"
    Check (-not (Test-Path (Join-Path $repo "data"))) "Show creates no folder"
    Check (-not (Test-Path $copy)) "Show makes no copy"

    Check (Refused { & $script -RepoRoot $repo -RunnerHours 0 }) "a runner time of 0 is refused"
    Check (Refused { & $script -RepoRoot $repo -RunnerHours 25 }) "a runner time over a day is refused"
    Check (Refused { & $script -RepoRoot $repo -EveryMinutes 1 }) "looking every minute is refused"
    Check (Refused { & $script -RepoRoot $repo -Branch "-upload-pack=x" }) "a branch that reads as an option is refused"
    Check (Refused { & $script -RepoRoot $repo -Remote "a b" }) "a remote with a space is refused"
    Check (Refused { & $script -RepoRoot $repo -Action Deploy }) "an unknown action is refused"

    # Windows PowerShell 5.1 has no $IsWindows and StrictMode throws on reading it, so
    # the only read must come after the Core edition test.
    $reads = @(Select-String -Path $script -Pattern '\$IsWindows' | Where-Object { $_.Line -notmatch '^\s*#' })
    Check ($reads.Count -eq 1 -and $reads[0].Line.Trim() -eq 'return [bool]$IsWindows') "the script reads `$IsWindows only behind the edition test"
    $text = Get-Content -Raw $script
    Check (-not ($text -match '\?\?|&&|\|\|')) "no PowerShell 7-only operators (the task runs Windows PowerShell 5.1)"

    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        foreach ($action in "Register", "Unregister") {
            $message = ""
            try { & $script -Action $action -RepoRoot $repo | Out-Null } catch { $message = $_.Exception.Message }
            Check ($message -match "need Windows") "$action stops off Windows"
        }
    }
    $status = (& $script -Action Status -RepoRoot $repo -Checkout $copy | Out-String)
    Check ($status.Contains("no backend installed yet")) "Status works before any setup"
    $message = ""
    try { & $script -Action Tick -RepoRoot $repo -Checkout $copy | Out-Null } catch { $message = $_.Exception.Message }
    Check ($message -match "no data folder") "Tick stops when the data folder is missing"

    $python = Get-Command python3 -ErrorAction SilentlyContinue
    if ($python) {
        $lock = Join-Path $root "uv.lock"
        Set-Content -Path $lock -Encoding UTF8 -Value @'
version = 1
[[package]]
name = "pydantic"
version = "2.14.4"
source = { registry = "https://pypi.org/simple" }
[[package]]
name = "ontheclock"
version = "0.1.0"
source = { editable = "." }
[[package]]
name = "numpy"
version = "2.5.5"
source = { registry = "https://pypi.org/simple" }
[[package]]
name = "numpy"
version = "2.6.0"
source = { registry = "https://pypi.org/simple" }
'@
        $pins = @(& $python.Source $helper $lock)
        Check ($LASTEXITCODE -eq 0) "lock-constraints reads a lock"
        Check (($pins -join ",") -eq "pydantic==2.14.4") "only single-version registry packages are pinned"
        $real = @(& $python.Source $helper (Join-Path $PSScriptRoot "../../backend/uv.lock"))
        Check ($LASTEXITCODE -eq 0 -and $real.Count -gt 20) "the backend lock gives pins"
        Check (@($real | Where-Object { $_ -notmatch '^[A-Za-z0-9._-]+==[^=\s]+$' }).Count -eq 0) "every pin is name==version"
    } else {
        Write-Output "skip lock-constraints checks: no python3"
    }
} finally {
    Remove-Item -Recurse -Force $root
}

if ($failures.Count) { Write-Output "$($failures.Count) check(s) failed"; exit 1 }
Write-Output "all checks passed"
