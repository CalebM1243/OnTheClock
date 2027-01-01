<#
.SYNOPSIS
Checks deploy/model-promote-task.ps1 without registering anything or reaching Railway:
Show changes nothing; Register and Unregister stop on a machine without Windows; the
run starts Python only when a request waits, passes the token in the child's
environment only (never its command line, never the log), drops the admin token, keeps
a path with an apostrophe whole, and is stopped when it runs too long; a new token is
43 URL-safe characters and reaches Railway through stdin only. Runs in CI on Linux
with bash stand-ins; exits 1 on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script = (Resolve-Path (Join-Path $PSScriptRoot "../model-promote-task.ps1")).Path
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-promote-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$repo = Join-Path $root "Caleb's repo"
$bin = Join-Path $root "bin"
New-Item -ItemType Directory -Path $repo, $bin | Out-Null
function Write-Stub([string]$path, [string]$body) {
    [IO.File]::WriteAllText($path, $body.Replace("`r`n", "`n"))
    chmod +x $path
}
try {
    # ------------------------------------------------------------------ Show
    $shown = (& $script -RepoRoot $repo -TokenFile (Join-Path $root "token") | Out-String)
    Check ($shown.Contains("admin models promote")) "Show names the command"
    Check ($shown.Contains("Caleb's repo")) "Show keeps a path with an apostrophe whole"
    Check ($shown.Contains("Nothing was changed")) "Show says it changed nothing"
    Check (-not (Test-Path (Join-Path $repo "data"))) "Show creates no folder"
    Check (-not (Test-Path (Join-Path $root "token"))) "Show makes no token"

    $refused = $false
    try { & $script -RepoRoot $repo -Server "http://example.com" | Out-Null } catch { $refused = $true }
    Check $refused "a server that is not https is refused"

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
    $token = "tok_" + ("x" * 40)
    $seen = Join-Path $root "seen"
    $python = Join-Path $bin "python"
    Write-Stub $python @"
#!/usr/bin/env bash
{ for a in "`$@"; do echo "arg:`$a"; done; echo "models:`${ONTHECLOCK_MODELS_TOKEN:-}"; echo "admin:`${ONTHECLOCK_ADMIN_TOKEN:-}"; } > '$seen'
echo "p1.json: pushed: models-x is live on the server (token `$ONTHECLOCK_MODELS_TOKEN)"
echo "a warning" >&2
exit 3
"@
    $env:ONTHECLOCK_ADMIN_TOKEN = "admin-should-not-pass"
    try {
        # No request: nothing runs, and the token is never read (it doesn't exist here).
        $code = Invoke-Run
        Check ($code -eq 0) "no request: exit 0"
        Check (-not (Test-Path $seen)) "no request: Python is not started"

        New-Item -ItemType Directory -Force -Path $inbox | Out-Null
        Set-Content (Join-Path $inbox "p1.json") '{"id": "p1", "models": "models-x"}'
        function Read-ModelsToken { return $token }
        function Get-Python { return $python }
        $code = Invoke-Run
        Check ($code -eq 3) "the command's exit code is passed on"
        $args = Get-Content $seen
        Check ($args -contains "arg:$data") "the data path (with an apostrophe) arrives as one argument"
        Check (($args -join "|") -eq "arg:-I|arg:-m|arg:ontheclock.cli|arg:admin|arg:models|arg:promote|arg:--data|arg:$data|arg:--server|arg:$Server|models:$token|admin:") "exact arguments; the token only in the environment; no admin token"
        $logged = Get-Content $log -Raw
        Check ($logged.Contains("is live on the server") -and $logged.Contains("a warning")) "the output and errors go to the log"
        Check (-not $logged.Contains($token)) "the token never reaches the log"

        # Too long: stopped, exit 124.
        Write-Stub $python "#!/usr/bin/env bash`nsleep 30`n"
        $runMinutes = 0.03
        $watch = [Diagnostics.Stopwatch]::StartNew()
        $code = Invoke-Run
        Check ($code -eq 124 -and $watch.Elapsed.TotalSeconds -lt 15) "a run that hangs is stopped"

        # -------------------------------------------- the hourly resend (#1024)
        $runMinutes = 20
        Remove-Item (Join-Path $inbox "p1.json")
        Write-Stub $python @"
#!/usr/bin/env bash
echo "`$*" > '$seen'
echo "resend models-x: pushed: models-x is live on the server"
exit 0
"@
        $state = Join-Path $inbox "state"
        Remove-Item $seen -ErrorAction SilentlyContinue

        # Nothing remembered: Python is not started; one log line a day says what to run.
        $code = Invoke-Run
        Check ($code -eq 0 -and -not (Test-Path $seen)) "no request, nothing remembered: Python is not started"
        $note = (Get-Content $log -Raw)
        Check ($note.Contains("To start remembering, once: Set-Content")) "nothing remembered: the log names the request file to write once"
        $before = ([regex]::Matches((Get-Content $log -Raw), "To start remembering")).Count
        $null = Invoke-Run
        Check (([regex]::Matches((Get-Content $log -Raw), "To start remembering")).Count -eq $before) "nothing remembered: the line is written once a day, not every run"

        # The line in the log, run exactly as printed (with a real folder name), is a
        # request the next task run acts on: promote starts.
        $line = @((Get-Content $log) | Where-Object { $_ -like "*To start remembering, once: *" })[0]
        $marker = "To start remembering, once: "
        $command = $line.Substring($line.IndexOf($marker) + $marker.Length)
        $command = $command.Substring(0, $command.LastIndexOf(" (")).Replace("models-<name>", "models-x")
        Invoke-Expression $command
        Check (Test-Path (Join-Path $inbox "again.json")) "the printed command writes the request file"
        Write-Stub $python "#!/usr/bin/env bash`necho `"`$*`" > '$seen'`nexit 0`n"
        $null = Invoke-Run
        Check ((Test-Path $seen) -and (Get-Content $seen -Raw).Contains("models promote")) "after the printed command, promote starts"
        Remove-Item (Join-Path $inbox "again.json"), $seen -ErrorAction SilentlyContinue
        Write-Stub $python @"
#!/usr/bin/env bash
echo "`$*" > '$seen'
echo "resend models-x: pushed: models-x is live on the server"
exit 0
"@
        Check (-not (Test-Path $seen)) "nothing remembered, second run: Python is still not started"

        # Remembered, never checked: it runs the resend command once.
        New-Item -ItemType Directory -Force -Path $state | Out-Null
        Set-Content (Join-Path $state "last-sent.json") '{"models": "models-x", "digest": "abc"}'
        $code = Invoke-Run
        Check ($code -eq 0 -and (Test-Path $seen)) "remembered, never checked: Python is started"
        Check ((Get-Content $seen -Raw).Trim() -eq "-I -m ontheclock.cli admin models resend --data $data --server $Server") "the resend command, with the data folder and the server"
        Check (-not (Get-Content $log -Raw).Contains($token)) "the token never reaches the log (resend)"

        # Checked a moment ago, or 30 minutes ago: no Python. Two hours ago: it runs.
        Remove-Item $seen
        $null = Invoke-Run
        Check (-not (Test-Path $seen)) "checked less than an hour ago: Python is not started"
        (Get-Item (Join-Path $state "resend-checked.txt")).LastWriteTime = (Get-Date).AddMinutes(-30)
        $null = Invoke-Run
        Check (-not (Test-Path $seen)) "checked 30 minutes ago: Python is not started"
        (Get-Item (Join-Path $state "resend-checked.txt")).LastWriteTime = (Get-Date).AddMinutes(-61)
        $null = Invoke-Run
        Check (Test-Path $seen) "checked over an hour ago: Python is started"

        # A failed resend still waits the hour (the stamp is written first).
        Write-Stub $python "#!/usr/bin/env bash`necho failed >&2`nexit 1`n"
        (Get-Item (Join-Path $state "resend-checked.txt")).LastWriteTime = (Get-Date).AddMinutes(-90)
        Check ((Invoke-Run) -eq 1) "a failed resend passes its exit code on"
        Write-Stub $python "#!/usr/bin/env bash`ntouch '$seen.again'`nexit 0`n"
        $null = Invoke-Run
        Check (-not (Test-Path "$seen.again")) "after a failed resend the next run does not start Python"

        # A waiting request still runs promote, not resend; the state folder is no request.
        Write-Stub $python "#!/usr/bin/env bash`necho `"`$*`" > '$seen'`nexit 0`n"
        Set-Content (Join-Path $inbox "p2.json") '{"id": "p2", "models": "models-x"}'
        $null = Invoke-Run
        Check ((Get-Content $seen -Raw).Contains("models promote")) "a waiting request runs promote"
        Remove-Item (Join-Path $inbox "p2.json")
        Check (@(Get-PendingRequests).Count -eq 0) "the remembered-send files are not mistaken for requests"
    }
    finally { Remove-Item Env:ONTHECLOCK_ADMIN_TOKEN -ErrorAction SilentlyContinue }

    # --------------------------------------------------------------- the token
    $made = New-ModelsToken
    Check ($made -match '^[A-Za-z0-9_-]{43}$') "a new token is 43 URL-safe characters"
    Check ($made -ne (New-ModelsToken)) "two new tokens differ"

    $stdin = Join-Path $root "stdin"
    $argv = Join-Path $root "argv"
    $railway = Join-Path $bin "railway"
    Write-Stub $railway @"
#!/usr/bin/env bash
echo "`$*" > '$argv'
cat > '$stdin'
echo "Set ONTHECLOCK_MODELS_TOKEN"
exit `${RAILWAY_STUB_EXIT:-0}
"@
    $savedPath = $env:PATH
    $env:PATH = $bin + [IO.Path]::PathSeparator + $env:PATH
    try {
        Set-RailwayToken $made 6>$null | Out-Null
        Check ((Get-Content $stdin -Raw).Trim() -eq $made) "the token reaches Railway through stdin"
        Check (-not (Get-Content $argv -Raw).Contains($made)) "the token is not on Railway's command line"
        Check ((Get-Content $argv -Raw).Trim() -eq "variable set ONTHECLOCK_MODELS_TOKEN --stdin --service OnTheClock") "the exact Railway command"
        $env:RAILWAY_STUB_EXIT = "1"
        $message = ""
        try { Set-RailwayToken $made 6>$null | Out-Null } catch { $message = "$_" }
        Check ($message -match "failed") "a failed Railway call stops Register"
    }
    finally {
        $env:PATH = $savedPath
        Remove-Item Env:RAILWAY_STUB_EXIT -ErrorAction SilentlyContinue
    }
}
finally {
    Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
}

if ($failures.Count -gt 0) {
    Write-Output ""
    Write-Output "$($failures.Count) check(s) failed"
    exit 1
}
Write-Output "all model promote task checks passed"
exit 0
