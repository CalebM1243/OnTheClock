<#
.SYNOPSIS
Checks deploy/job-runner-task.ps1 without registering anything: -Action Show prints the
plan and changes nothing, bad values are refused, Register and Unregister stop off
Windows, and deploy/lock-constraints.py pins exactly the registry packages of a lock.
Runs in CI on Linux and under Windows PowerShell 5.1 on Windows; exits 1 on any failed
check. The real setup, a queued job and a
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
    # The runner holds the file its output goes to for hours; Register's own steps must
    # still be able to log (a held job-runner.log made every git fetch "fail").
    $runLine = @(Select-String -Path $script -Pattern '"jobs", "run"' | Where-Object { $_.Line -match 'Start-Logged' })
    Check ($runLine.Count -eq 1 -and $runLine[0].Line -match '-LogFile \$RunLog') "the runner's output goes to its own log, not job-runner.log"
    $aside = Join-Path $root "aside copy"
    $shown = (& $script -RepoRoot $repo -Checkout $copy -ExtensionCheckout "$aside/" -EveryMinutes 20 | Out-String)
    Check ($shown.Contains("-ExtensionCheckout `"$aside`"") -and $shown.Contains("-EveryMinutes 20")) "the task passes the extension's copy and how often to look"
    Check ($shown.Contains("while a runner runs: every 20 minutes, built in $aside")) "Show names the build while a runner runs"
    $default = (& $script -RepoRoot $repo -Checkout $copy | Out-String)
    Check ($default.Contains("-ExtensionCheckout `"$copy-extension`"")) "the extension's copy defaults to one beside the runner copy"
    Check (-not (Test-Path $aside)) "Show makes no extension copy"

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

    # Set-ExtensionFolder, taken from the script itself and run on stand-in folders.
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($script, [ref]$null, [ref]$null)
    $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq "Set-ExtensionFolder" }, $true)
    . ([scriptblock]::Create($definition.Extent.Text))
    $built = Join-Path $root "built"
    $target = Join-Path $root "dist/extension"
    New-Item -ItemType Directory -Force -Path $built, $target | Out-Null
    Set-Content (Join-Path $built "manifest.json") "new"
    Set-Content (Join-Path $target "manifest.json") "old"
    Set-ExtensionFolder $built $target
    Check ((Get-Content (Join-Path $target "manifest.json")) -eq "new") "the new extension replaces the old"
    Check (-not (Test-Path "$target.old") -and -not (Test-Path "$target.new")) "and nothing is left beside it"

    Set-Content (Join-Path $built "manifest.json") "newer"
    $script:moves = 0
    function Move-Item {
        # Stand-in: the second move (new folder into place) fails, as a locked file would.
        $script:moves += 1
        if ($script:moves -eq 2) { throw "stand-in: folder in use" }
        Microsoft.PowerShell.Management\Move-Item @args
    }
    $failed = $false
    try { Set-ExtensionFolder $built $target } catch { $failed = $true }
    Remove-Item Function:\Move-Item
    Check $failed "a failed swap is reported"
    Check ((Get-Content (Join-Path $target "manifest.json")) -eq "new") "and the old extension is put back"

    # A run cut short between the two moves: the folder is missing, the last good copy is .old.
    Move-Item $target "$target.old"
    Set-ExtensionFolder $built $target
    Check ((Get-Content (Join-Path $target "manifest.json")) -eq "newer") "after a cut-short run the next swap still lands"
    Check (-not (Test-Path "$target.old")) "with nothing left over"
    Move-Item $target "$target.old"
    Set-Content (Join-Path $built "manifest.json") "broken"
    Remove-Item -Recurse -Force $built
    $failed = $false
    try { Set-ExtensionFolder $built $target } catch { $failed = $true }
    Check ($failed -and (Get-Content (Join-Path $target "manifest.json")) -eq "newer") "a leftover .old is restored, never deleted, when the folder is missing"

    # Start-Logged and Wait-Runner, taken from the script: the runner is started without
    # waiting, and the extension is looked at on a timer until the runner exits.
    foreach ($name in "Test-OnWindows", "Format-Argument", "New-LoggedStart", "Start-Logged", "Wait-Runner",
        "Test-ExtensionCurrent", "Lock-Extension") {
        $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name }, $true)
        . ([scriptblock]::Create($definition.Extent.Text))
    }
    $Logs = Join-Path $root "logs"
    $RepoRoot = $root
    $script:logged = [System.Collections.Generic.List[string]]::new()
    function Write-Log([string]$text) { $script:logged.Add($text) }
    $out = Join-Path $root "runner output.log"
    if (Test-OnWindows) {
        $process = Start-Logged "powershell.exe" @("-NoProfile", "-Command", "Write-Output started; Start-Sleep -Milliseconds 2600; exit 7") -LogFile $out
    } else {
        $process = Start-Logged "/bin/sh" @("-c", "echo started; sleep 2.6; exit 7") -LogFile $out
    }
    Check (-not $process.HasExited) "Start-Logged returns while the program still runs"
    $script:calls = 0
    $between = { $script:calls += 1; if ($script:calls -eq 1) { throw "stand-in: build failed" } }
    $code = Wait-Runner $process 500 $between
    Check ($code -eq 7) "Wait-Runner returns the runner's exit code"
    Check ($script:calls -ge 3) "and looks at the extension while it runs ($($script:calls) times)"
    Check (@($script:logged | Where-Object { $_ -match "stand-in: build failed" }).Count -eq 1) "a failed look is logged and the wait goes on"
    Check ((Get-Content -Raw $out) -match "started") "the runner's output goes to its log"

    $ClientsDist = Join-Path $root "clients/dist"
    $ExtensionTarget = Join-Path $ClientsDist "extension"
    $ExtensionStamp = Join-Path $ClientsDist "ontheclock-build.txt"
    $ExtensionLock = Join-Path $ClientsDist "ontheclock-build.lock"
    Check (-not (Test-ExtensionCurrent "abc")) "no build yet is not current"
    New-Item -ItemType Directory -Force -Path $ExtensionTarget | Out-Null
    Set-Content (Join-Path $ExtensionTarget "manifest.json") "{}"
    Set-Content $ExtensionStamp "abc"
    Check (Test-ExtensionCurrent "abc") "a build of the same clients/ tree is current"
    Check (-not (Test-ExtensionCurrent "def")) "a build of another tree is not"
    $first = Lock-Extension
    $second = Lock-Extension
    Check ($null -ne $first -and $null -eq $second) "only one build at a time holds the lock"
    $first.Dispose()
    $third = Lock-Extension
    Check ($null -ne $third) "the lock is free again once the build ends"
    $third.Dispose()

    # Watch-Runner, taken from the script: the Tick's own runner is watched every
    # -EveryMinutes minutes, and the look builds aside unless -NoExtension.
    $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq "Watch-Runner" }, $true)
    . ([scriptblock]::Create($definition.Extent.Text))
    function Wait-Runner($Process, $EveryMs, $Between) { $script:watchEvery = $EveryMs; & $Between; return 5 }
    function Update-ExtensionAside([string]$gitExe) { $script:asides += 1; $script:asideGit = $gitExe }
    $EveryMinutes = 20
    $NoExtension = $false
    $script:asides = 0
    $code = Watch-Runner $null "stand-in git"
    Check ($code -eq 5 -and $script:watchEvery -eq 1200000) "the Tick's runner is watched every -EveryMinutes minutes"
    Check ($script:asides -eq 1 -and $script:asideGit -eq "stand-in git") "and each look builds aside with the Tick's git"
    $NoExtension = $true
    $null = Watch-Runner $null "stand-in git"
    Check ($script:asides -eq 1) "-NoExtension turns the look off"
    $NoExtension = $false
    Remove-Item Function:\Wait-Runner, Function:\Update-ExtensionAside

    # Update-Extension, taken from the script, with stand-in git and npm: the lock is
    # released after a build, after a failed build, and a tree built meanwhile is skipped.
    $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq "Update-Extension" }, $true)
    . ([scriptblock]::Create($definition.Extent.Text))
    $aside = Join-Path $root "aside"
    New-Item -ItemType Directory -Force -Path (Join-Path $aside "clients") | Out-Null
    function Stand-Git { if ($args -contains "rev-parse") { return "tree2" } }
    function Find-Npm { return "stand-in npm" }
    $script:npmRuns = 0
    $script:npmFails = $false
    function Invoke-Logged([string]$Program, [string[]]$Arguments, [string]$WorkDir) {
        $script:npmRuns += 1
        if ($script:npmFails) { return 1 }
        if ($Arguments -contains "build:extension") {
            New-Item -ItemType Directory -Force -Path (Join-Path $WorkDir "dist/extension") | Out-Null
            Set-Content (Join-Path $WorkDir "dist/extension/manifest.json") "tree2"
        }
        return 0
    }
    $script:npmFails = $true
    Update-Extension "Stand-Git" $aside
    Check (@($script:logged | Where-Object { $_ -match "npm ci failed" }).Count -eq 1) "a failed build is logged"
    $free = Lock-Extension
    Check ($null -ne $free) "and leaves the lock free"
    if ($free) { $free.Dispose() }
    $script:npmFails = $false
    Update-Extension "Stand-Git" $aside
    Check ((Get-Content (Join-Path $ExtensionTarget "manifest.json")) -eq "tree2" -and (Get-Content $ExtensionStamp) -eq "tree2") "a build lands and is stamped"
    $free = Lock-Extension
    Check ($null -ne $free) "and leaves the lock free for the next look"
    if ($free) { $free.Dispose() }
    $script:npmRuns = 0
    Update-Extension "Stand-Git" $aside
    Check ($script:npmRuns -eq 0) "a tree already built is not built again"
    Remove-Item Function:\Invoke-Logged, Function:\Find-Npm, Function:\Stand-Git

    # Test-LogWritable, taken from the script: a log another program holds is noticed.
    $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq "Test-LogWritable" }, $true)
    . ([scriptblock]::Create($definition.Extent.Text))
    $Log = Join-Path $root "held.log"
    Check (Test-LogWritable) "a missing log counts as writable"
    Set-Content $Log "x"
    Check (Test-LogWritable) "a free log is writable"
    if ($PSVersionTable.PSEdition -ne "Core" -or $IsWindows) {
        $held = [IO.File]::Open($Log, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        try { Check (-not (Test-LogWritable)) "a log another program appends to is not" } finally { $held.Dispose() }
    }

    $python = Get-Command python3 -ErrorAction SilentlyContinue
    if ($python) {
        $lock = Join-Path $root "uv.lock"
        # WriteAllText writes UTF-8 without a BOM; Windows PowerShell's -Encoding UTF8 adds
        # one, which uv never writes and TOML does not allow.
        [IO.File]::WriteAllText($lock, @'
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
'@)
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
