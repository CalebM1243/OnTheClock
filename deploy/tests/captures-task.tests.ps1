<#
.SYNOPSIS
Checks deploy/captures-task.ps1 without registering anything: Show changes nothing;
Register and Unregister stop on a machine without Windows; the run passes the token in
the child's environment only (never its command line, never the log), drops the admin
token, keeps a path with an apostrophe whole, passes on the exit code and is stopped
when it runs too long. Runs in CI on Linux with bash stand-ins; exits 1 on any failed
check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script = (Resolve-Path (Join-Path $PSScriptRoot "../captures-task.ps1")).Path
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-captures-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$repo = Join-Path $root "Caleb's repo"
$bin = Join-Path $root "bin"
New-Item -ItemType Directory -Path $repo, $bin | Out-Null
function Write-Stub([string]$path, [string]$body) {
    [IO.File]::WriteAllText($path, $body.Replace("`r`n", "`n"))
    chmod +x $path
}
try {
    $shown = (& $script -RepoRoot $repo -At "07:30" -TokenFile (Join-Path $root "token") | Out-String)
    Check ($shown -match "daily at 07:30") "Show names the time"
    Check ($shown.Contains("admin captures pull")) "Show names the command"
    Check ($shown.Contains("Caleb's repo")) "Show keeps a path with an apostrophe whole"
    Check ($shown.Contains("Nothing was changed")) "Show says it changed nothing"
    Check (-not (Test-Path (Join-Path $repo "data"))) "Show creates no folder"

    foreach ($bad in @{ At = "25:00" }, @{ Server = "http://example.com" }) {
        $refused = $false
        try { & $script -RepoRoot $repo @bad | Out-Null } catch { $refused = $true }
        Check $refused "$($bad.Keys) $($bad.Values) is refused"
    }

    $unguarded = @(Select-String -Path $script -Pattern '\$IsWindows' |
        Where-Object { $_.Line -notmatch '^\s*#' -and $_.Line -notmatch 'PSEdition -eq "Core" -and -not \$IsWindows' })
    Check ($unguarded.Count -eq 0) "the script reads `$IsWindows only on PowerShell Core"
    $nonAscii = @([IO.File]::ReadAllBytes($script) | Where-Object { $_ -gt 127 }).Count
    Check ($nonAscii -eq 0) "the script is plain ASCII (Windows PowerShell 5.1 reads it as ANSI)"

    if ($PSVersionTable.PSEdition -eq "Core" -and -not $IsWindows) {
        foreach ($action in "Register", "Unregister") {
            $message = ""
            try { & $script -Action $action -RepoRoot $repo | Out-Null } catch { $message = "$_" }
            Check ($message -match "need Windows") "$action stops with a clear message off Windows"
        }
    }

    # ------------------------------------------------- the run, with stand-ins
    . $script -RepoRoot $repo -TokenFile (Join-Path $root "no-token-here") -RunnerCheckout (Join-Path $root "none")

    $message = ""
    try { Read-ModelsToken | Out-Null } catch { $message = "$_" }
    Check ($message -match "model-promote-task.ps1 -Action Register") "a missing token says how to make one"

    foreach ($empty in "", "   ") {
        $message = ""
        try { Assert-Token $empty | Out-Null } catch { $message = "$_" }
        Check ($message -match "is empty") "an empty token is refused"
    }

    $token = "tok_" + ("x" * 40)
    $seen = Join-Path $root "seen"
    $python = Join-Path $bin "python"
    Write-Stub $python @"
#!/usr/bin/env bash
printf '%s\n' "`$@" > "$seen.args"
printf '%s' "`$ONTHECLOCK_MODELS_TOKEN" > "$seen.token"
printf '%s' "`${ONTHECLOCK_ADMIN_TOKEN:-none}" > "$seen.admin"
echo "a stray echo of `$ONTHECLOCK_MODELS_TOKEN"
exit 3
"@
    if (-not $IsWindows) {
        $env:ONTHECLOCK_ADMIN_TOKEN = "admin-should-not-pass"
        $code = Invoke-Pull -Token $token -Python $python
        Remove-Item Env:\ONTHECLOCK_ADMIN_TOKEN
        $words = @(Get-Content "$seen.args")
        $logText = Get-Content -Raw (Join-Path $repo "data/server-captures/task.log")
        Check ($code -eq 3) "the command's exit code is passed on"
        Check (($words -join " ").Contains("admin captures pull --out")) "the pull command is run"
        Check (@($words | Where-Object { $_ -like "*Caleb's repo*server-captures" }).Count -eq 1) "the folder is one word"
        Check (-not (($words -join " ").Contains($token))) "the token is not on the command line"
        Check ((Get-Content -Raw "$seen.token") -eq $token) "the token is in the environment"
        Check ((Get-Content -Raw "$seen.admin") -eq "none") "the admin token is dropped"
        Check (-not $logText.Contains($token) -and $logText.Contains("<token>")) "the log never holds the token"

        Check (-not (($words -join " ").Contains("--new-record"))) "a plain run never passes --new-record"
        $code = Invoke-Pull -Token $token -Python $python -NewRecord
        $words = @(Get-Content "$seen.args")
        Check ($words -contains "--new-record") "-NewRecord passes --new-record to the command"
        function Read-ModelsToken { return $token }
        function Get-Python { return $python }
        $code = Invoke-Run
        $words = @(Get-Content "$seen.args")
        Check (-not ($words -contains "--new-record")) "the scheduled run (Invoke-Run) never passes --new-record"

        $refused = ""
        try { & $script -Action Register -NewRecord -RepoRoot $repo | Out-Null } catch { $refused = "$_" }
        Check ($refused -match "works only with -Action RunNow") "-NewRecord with any other action is refused"

        Write-Stub $python "#!/usr/bin/env bash`nexec sleep 60`n"
        $runMinutes = 0.02
        $watch = [Diagnostics.Stopwatch]::StartNew()
        $code = Invoke-Pull -Token $token -Python $python
        Check ($code -eq 124 -and $watch.Elapsed.TotalSeconds -lt 40) "a run that hangs is stopped"
    }
} finally {
    Remove-Item -Recurse -Force $root
}

if ($failures.Count) { Write-Output "$($failures.Count) check(s) failed"; exit 1 }
Write-Output "all checks passed"
