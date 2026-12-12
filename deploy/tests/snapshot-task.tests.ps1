<#
.SYNOPSIS
Checks deploy/snapshot-task.ps1 without registering anything: -Action Show prints the
command and changes nothing, bad times are refused, and on a machine without Windows
scheduled tasks Register and Unregister stop with a clear message. Runs in CI on Linux;
exits 1 on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script = (Resolve-Path (Join-Path $PSScriptRoot "../snapshot-task.ps1")).Path
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-snapshot-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$repo = Join-Path $root "Caleb's repo"
New-Item -ItemType Directory -Path $repo | Out-Null
try {
    $shown = (& $script -RepoRoot $repo -At "07:30" | Out-String)
    Check ($shown -match "daily at 07:30") "Show names the time"
    Check ($shown.Contains("sleeper snapshot --out")) "Show names the command"
    Check ($shown.Contains("Caleb's repo")) "Show keeps a path with an apostrophe whole"
    Check ($shown.Contains("Nothing was changed")) "Show says it changed nothing"
    Check (-not (Test-Path (Join-Path $repo "data"))) "Show creates no folder"

    $refused = $false
    try { & $script -RepoRoot $repo -At "25:00" | Out-Null } catch { $refused = $true }
    Check $refused "a time that does not exist is refused"

    # Windows PowerShell 5.1 has no $IsWindows and StrictMode throws on reading it, so
    # every read of it in the script must sit behind a Core edition test.
    $unguarded = @(Select-String -Path $script -Pattern '\$IsWindows' |
        Where-Object { $_.Line -notmatch '^\s*#' -and $_.Line -notmatch 'PSEdition -eq "Core" -and -not \$IsWindows' })
    Check ($unguarded.Count -eq 0) "the script reads `$IsWindows only on PowerShell Core"

    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        foreach ($action in "Register", "Unregister") {
            $message = ""
            try { & $script -Action $action -RepoRoot $repo | Out-Null } catch { $message = $_.Exception.Message }
            Check ($message -match "need Windows") "$action stops off Windows"
        }
        $message = ""
        try { & $script -Action RunNow -RepoRoot $repo | Out-Null } catch { $message = $_.Exception.Message }
        Check ($message -match "is missing") "RunNow stops when the backend is not set up"
    }
} finally {
    Remove-Item -Recurse -Force $root
}

if ($failures.Count) { Write-Output "$($failures.Count) check(s) failed"; exit 1 }
Write-Output "all checks passed"
