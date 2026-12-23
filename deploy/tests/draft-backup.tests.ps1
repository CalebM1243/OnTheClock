<#
.SYNOPSIS
Runs deploy/draft-backup.ps1 for real (a real Python virtual environment, a real child
process, real ports) against a stand-in for uvicorn that answers /healthz and keeps a
projections file, in a throwaway repository. It checks: no backend, no models, broken
models (and the next-newest ones used instead), a port taken, a server that never
answers (the script stops at its time limit), the happy path, what the server is started
with (127.0.0.1 only, its own settings, no other ONTHECLOCK_* variable), Start's printed
steps, and that no server process is left behind in any case. Runs in CI on Linux and
under Windows PowerShell 5.1; nothing here reaches Sleeper or changes anything outside
a temporary folder. Exits 1 on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script = (Resolve-Path (Join-Path $PSScriptRoot "../draft-backup.ps1")).Path
$stubs = (Resolve-Path (Join-Path $PSScriptRoot "draft-backup-stub")).Path
$shell = (Get-Process -Id $PID).Path
$onWindows = $PSVersionTable.PSEdition -ne "Core" -or $IsWindows
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}

$python = (Get-Command python3, python -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $python) { throw "Python is needed to make the stand-in's virtual environment" }

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-backup-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$out = Join-Path $root "stub-out"
New-Item -ItemType Directory -Path $out | Out-Null
$env:OTC_STUB_OUT = $out
$env:PYTHONPATH = $stubs

function New-Repo([string]$Name, [switch]$Venv) {
    $repo = Join-Path $root $Name
    New-Item -ItemType Directory -Path (Join-Path $repo "data") | Out-Null
    if ($Venv) {
        New-Item -ItemType Directory -Path (Join-Path $repo "backend") | Out-Null
        & $python -m venv --without-pip (Join-Path $repo "backend/.venv")
        if ($LASTEXITCODE -ne 0) { throw "could not make a virtual environment" }
    }
    return $repo
}

function New-Models([string]$Repo, [string]$Name, [datetime]$Written, [switch]$Broken) {
    $folder = Join-Path $Repo "data/$Name"
    New-Item -ItemType Directory -Path $folder | Out-Null
    Set-Content -LiteralPath (Join-Path $folder "archetypes.json") -Value "{}"
    Set-Content -LiteralPath (Join-Path $folder "adp.json") -Value "{}"
    if ($Broken) { Set-Content -LiteralPath (Join-Path $folder "broken.flag") -Value "x" }
    (Get-Item -LiteralPath $folder).LastWriteTime = $Written
    return $folder
}

function Invoke-Backup([string[]]$Arguments) {
    # Runs the script in a window of its own, like the owner would; returns text and exit code.
    $text = (& $shell -NoProfile -ExecutionPolicy Bypass -File $script @Arguments 2>&1 | Out-String)
    return [pscustomobject]@{ Text = $text; Code = $LASTEXITCODE }
}

function Test-Gone {
    # No stand-in server from any run is still alive (given a few seconds to go).
    $pidFile = Join-Path $out "pids.txt"
    if (-not (Test-Path $pidFile)) { return $true }
    $ids = @(Get-Content $pidFile | Where-Object { $_ } | ForEach-Object { [int]$_ })
    for ($i = 0; $i -lt 40; $i++) {
        $alive = @($ids | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
        if ($alive.Count -eq 0) { return $true }
        Start-Sleep -Milliseconds 250
    }
    return $false
}

function Get-Stub([string]$File) { Get-Content -Raw -LiteralPath (Join-Path $out $File) | ConvertFrom-Json }
function Reset-Stub { Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $out "argv.json"), (Join-Path $out "env.json") }

try {
    # --- nothing to run
    $bare = New-Repo "no-backend"
    $r = Invoke-Backup @("-RepoRoot", $bare)
    Check ($r.Code -eq 1 -and $r.Text -match "NOT READY" -and $r.Text -match "home-setup") "no backend: not ready, says how to set it up"

    $repo = New-Repo "repo with 'quote" -Venv
    $r = Invoke-Backup @("-RepoRoot", $repo)
    Check ($r.Code -eq 1 -and $r.Text -match "no trained models") "no models: not ready, says so"
    $r = Invoke-Backup @("-RepoRoot", $repo, "-Models", (Join-Path $repo "data/nowhere"))
    Check ($r.Code -eq 1 -and $r.Text -match "does not exist") "-Models naming a missing folder is refused"
    $empty = Join-Path $repo "data/models-empty"
    New-Item -ItemType Directory -Path $empty | Out-Null
    $r = Invoke-Backup @("-RepoRoot", $repo, "-Models", $empty)
    Check ($r.Code -eq 1 -and $r.Text -match "archetypes.json") "-Models without the model files is refused"
    Check (-not (Test-Path (Join-Path $out "pids.txt"))) "nothing was started for any of those"

    # --- broken models, then the next newest used
    $old = New-Models $repo "models-old" ([datetime]"2026-01-01")
    $bad = New-Models $repo "models-new" ([datetime]"2026-06-01") -Broken
    $r = Invoke-Backup @("-RepoRoot", $repo, "-TimeoutSeconds", "40")
    Check ($r.Code -eq 0 -and $r.Text -match "Ready") "newest models broken: the older ones are used and it says Ready"
    Check ($r.Text -match "did not accept" -and $r.Text.Contains($bad)) "it says which models folder was not accepted"
    $env1 = Get-Stub "env.json"
    Check ($env1.ONTHECLOCK_MODELS_DIR -eq $old) "the server ran with the models it accepted"
    Check (Test-Gone) "no server left after the check"

    Remove-Item -Recurse -Force $old
    $r = Invoke-Backup @("-RepoRoot", $repo, "-TimeoutSeconds", "20")
    Check ($r.Code -eq 1 -and $r.Text -match "NOT READY" -and $r.Text -match "no models folder worked") "only broken models: not ready"
    Check (Test-Gone) "no server left after broken models"
    Remove-Item -Recurse -Force $bad

    # --- happy path: newest folder, exact settings, no other variable, 127.0.0.1 only
    New-Models $repo "models-a" ([datetime]"2026-02-01") | Out-Null
    $newest = New-Models $repo "models-b" ([datetime]"2026-03-01")
    $env:ONTHECLOCK_ACCOUNTS_DB = Join-Path $repo "accounts.db"
    $env:ONTHECLOCK_STATUS_TOKEN = "must-not-reach-the-server"
    Reset-Stub
    $r = Invoke-Backup @("-RepoRoot", $repo, "-TimeoutSeconds", "40")
    Remove-Item Env:ONTHECLOCK_ACCOUNTS_DB, Env:ONTHECLOCK_STATUS_TOKEN
    Check ($r.Code -eq 0 -and $r.Text -match "(?m)^Ready\.") "happy path: Ready"
    Check ($r.Text -match "projections-2027") "it names the saved copy of the projections"
    $kept = Join-Path $repo "data/draft-backup/kept"
    Check (Test-Path (Join-Path $kept "projections-2027.json.gz")) "a copy of the projections was kept in data/draft-backup/kept"
    $settings = Get-Stub "env.json"
    $names = @($settings.PSObject.Properties.Name | Sort-Object)
    Check (($names -join ",") -eq "ONTHECLOCK_ADVICE_PROJECTIONS,ONTHECLOCK_KEPT_DIR,ONTHECLOCK_MODELS_DIR") "the server gets exactly three ONTHECLOCK settings (no accounts file, no token)"
    Check ($settings.ONTHECLOCK_ADVICE_PROJECTIONS -eq "sleeper") "projections come from Sleeper"
    Check ($settings.ONTHECLOCK_MODELS_DIR -eq $newest) "the newest models folder is used"
    Check ($settings.ONTHECLOCK_KEPT_DIR -eq $kept) "saved copies go to data/draft-backup/kept"
    $argv = @((Get-Stub "argv.json"))
    Check ($argv[$argv.IndexOf("--host") + 1] -eq "127.0.0.1") "the server listens on 127.0.0.1 only"
    Check (Test-Gone) "no server left after the check"

    # --- a Sleeper read that never produces a copy
    Remove-Item -Recurse -Force $kept
    $env:OTC_STUB_NOKEPT = "1"
    $r = Invoke-Backup @("-RepoRoot", $repo, "-TimeoutSeconds", "8")
    Remove-Item Env:OTC_STUB_NOKEPT
    Check ($r.Code -eq 1 -and $r.Text -match "could not read Sleeper") "no saved copy of the projections: not ready, says why"
    Check (Test-Gone) "no server left when the projections were never read"

    # --- the port is taken
    $holder = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Loopback), 0
    $holder.Start()
    $taken = ([System.Net.IPEndPoint]$holder.LocalEndpoint).Port
    try {
        $r = Invoke-Backup @("-RepoRoot", $repo, "-Port", "$taken")
        Check ($r.Code -eq 1 -and $r.Text -match "port $taken is used by" -and $r.Text -match "-Port") "Check: a taken port is named, with the way out"
        $r = Invoke-Backup @("-RepoRoot", $repo, "-Action", "Start", "-Port", "$taken")
        Check ($r.Code -eq 1 -and $r.Text -match "port $taken is used by" -and $r.Text -match "-Port") "Start: a taken port is named, with the way out"
    } finally { $holder.Stop() }

    # --- a server that never answers: the script stops at its time limit
    $env:OTC_STUB = "silent"
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-Backup @("-RepoRoot", $repo, "-TimeoutSeconds", "6")
    $clock.Stop()
    Remove-Item Env:OTC_STUB
    Check ($r.Code -eq 1 -and $r.Text -match "NOT READY") "a server that never answers: not ready"
    Check ($clock.Elapsed.TotalSeconds -lt 30) "it gave up at its time limit ($([int]$clock.Elapsed.TotalSeconds) s)"
    Check (Test-Gone) "no server left after one that never answered"

    # --- Settings prints what the tests of the real server start it with
    $r = Invoke-Backup @("-RepoRoot", $repo, "-Action", "Settings", "-Port", "8123", "-SleeperUrl", "http://127.0.0.1:9")
    $shown = $r.Text | ConvertFrom-Json
    Check ($shown.arguments -contains "127.0.0.1" -and $shown.arguments -contains "8123" -and $shown.arguments -contains "ontheclock.main:app") "Settings shows the command line"
    Check ($shown.env.ONTHECLOCK_SLEEPER_BASE_URL -eq "http://127.0.0.1:9/v1") "Settings shows a stand-in Sleeper address when given one"

    # --- Start: the three steps, the server up, and gone when the window is
    $startOut = Join-Path $root "start.out"
    $startErr = Join-Path $root "start.err"
    $free = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Loopback), 0
    $free.Start(); $port = ([System.Net.IPEndPoint]$free.LocalEndpoint).Port; $free.Stop()
    $hidden = @{}
    if ($onWindows) { $hidden["WindowStyle"] = "Hidden" }
    $window = Start-Process -FilePath $shell -PassThru @hidden -RedirectStandardOutput $startOut -RedirectStandardError $startErr `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$script`"", "-RepoRoot", "`"$repo`"", "-Action", "Start", "-Port", "$port")
    try {
        $deadline = (Get-Date).AddSeconds(60)
        $text = ""
        while ((Get-Date) -lt $deadline) {
            if (Test-Path $startOut) { $text = Get-Content -Raw $startOut }
            if ($text -match "RUNNING" -and $text -match "After the draft") { break }
            Start-Sleep -Milliseconds 300
        }
        Check ($text -match "RUNNING at http://127.0.0.1:$port") "Start says where the server runs"
        Check ($text -match "Server address = http://127.0.0.1:$port" -and $text -match "Reload the draft tab" -and $text -match "After the draft") "Start prints the three steps"
        Check ($text -match "keep this window open") "Start says the window must stay open"
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/healthz" -TimeoutSec 5
        Check ($health.models -eq "present") "the server answers on that port with its models"
        Check (-not $window.HasExited) "Start stays open while the server runs"
    } finally {
        if ($onWindows) { & taskkill.exe /PID $window.Id /T /F 2>&1 | Out-Null } else { & pkill -KILL -P $window.Id 2>$null; $window.Kill() }
    }
    Check (Test-Gone) "the server is gone when its window is"

    # --- Windows PowerShell 5.1 has no $IsWindows, and StrictMode throws on reading it
    $unguarded = @(Select-String -Path $script -Pattern '\$IsWindows' |
        Where-Object { $_.Line -notmatch '^\s*#' -and $_.Line -notmatch 'PSEdition -eq "Core" -and -not \$IsWindows' })
    Check ($unguarded.Count -eq 0) "the script reads `$IsWindows only on PowerShell Core"
} finally {
    Remove-Item Env:OTC_STUB_OUT, Env:PYTHONPATH -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
}

if ($failures.Count) { Write-Output "$($failures.Count) check(s) failed"; exit 1 }
Write-Output "all checks passed"
