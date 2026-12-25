<#
.SYNOPSIS
Checks deploy/pc-tasks-lib.ps1 and how the job runner's tick uses it, with stand-ins (no
task is registered, no program but a stand-in is run): a missing task is registered once,
an unchanged one is not touched, an outdated one is updated, one removed on purpose stays
removed, a missing token skips that task, a failing registration never stops the rest;
a waiting job is queued exactly once and never while STOP exists; the daily tasks run the
job runner's copy of the code and fall back to the clone's when it does not start.
Runs in CI on Linux (PowerShell 7) and on Windows (Windows PowerShell 5.1); exits 1 on any
failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$deploy = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
. (Join-Path $deploy "pc-tasks-lib.ps1")
$onWindows = $PSVersionTable.PSEdition -ne "Core" -or $IsWindows
$script:failures = [System.Collections.Generic.List[string]]::new()
function Check($ok, [string]$what) {
    $ok = ($ok -is [bool]) -and $ok
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $script:failures.Add($what) }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-pctasks-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$repo = Join-Path $root "Caleb's repo"
$scripts = Join-Path $root "runner copy/deploy"
New-Item -ItemType Directory -Force -Path (Join-Path $repo "data"), $scripts | Out-Null
try {
    # --------------------------------------------------------- the real task list
    $names = @(Get-PcTaskNames $deploy)
    Check ($names[0] -eq "OnTheClock job runner" -and $names.Count -eq 5) "the list names the job runner and four more tasks"
    $listed = @(Get-PcTaskList $deploy)
    Check (@($listed | Where-Object { -not (Test-Path (Join-Path $deploy $_.script)) }).Count -eq 0) "every listed task has its script"
    Check (@($listed | Where-Object { $_.script -eq "job-runner-task.ps1" }).Count -eq 0) "the tick never lists its own task"
    $tokenUsers = @($listed | Where-Object { $_.needsToken } | ForEach-Object { $_.script })
    Check (($tokenUsers -join ",") -eq "model-promote-task.ps1,captures-task.ps1") "the two token tasks are marked as needing the token"
    foreach ($entry in $listed) {
        $text = Get-Content -Raw (Join-Path $deploy $entry.script)
        Check ($text.Contains("Set-TaskRemoved") -and $text.Contains("Clear-TaskRemoved")) "$($entry.script): Unregister leaves a marker and Register clears it"
    }
    $library = Get-Content -Raw (Join-Path $deploy "pc-tasks-lib.ps1")
    Check (-not ($library -match '\?\?|&&|\|\|')) "the library has no PowerShell 7-only operators"
    Check (-not ($library -match 'NewToken|ConvertFrom-SecureString|ConvertTo-SecureString')) "the library never touches a token"

    # --------------------------------------------------------- Sync-PcTasks
    foreach ($entry in $listed) { Set-Content (Join-Path $scripts $entry.script) "# $($entry.script) v1" }
    Set-Content (Join-Path $scripts "hidden-launch.vbs") "' v1"
    Copy-Item (Join-Path $deploy "pc-tasks.json"), (Join-Path $deploy "pc-tasks-lib.ps1") -Destination $scripts
    $token = Join-Path $root "models_token.dpapi"
    $script:registered = [System.Collections.Generic.List[string]]::new()   # task script names registered
    $script:exist = @{}                                                       # script name -> true once registered
    $script:fail = @()
    $script:log = [System.Collections.Generic.List[string]]::new()
    $byScript = @{}
    foreach ($entry in $listed) { $byScript[$entry.name] = $entry.script }
    $exists = { param($name) return [bool]$script:exist[$byScript[$name]] }
    $register = {
        param($path)
        $leaf = Split-Path $path -Leaf
        if ($script:fail -contains $leaf) { return 1 }
        $script:registered.Add($leaf)
        $script:exist[$leaf] = $true
        return 0
    }
    $logger = { param($line) $script:log.Add($line) }
    function Invoke-Sync { return (Sync-PcTasks -ScriptDir $scripts -RepoRoot $repo -TokenFile $token -TaskExists $exists -Register $register -OnLog $logger) }

    $null = Invoke-Sync
    Check (($script:registered -join ",") -eq "snapshot-task.ps1,news-task.ps1") "tasks that need no token are registered once (the token tasks are skipped)"
    Check (@($script:log | Where-Object { $_ -match "model promote.*needs the models token" }).Count -eq 1) "a missing token skips that task and says so"
    $logged = $script:log.Count
    $null = Invoke-Sync
    Check ($script:registered.Count -eq 2) "an unchanged, registered task is not touched again"
    Check ($script:log.Count -eq $logged) "and a tick with nothing to do writes nothing to the log (a skip is told once)"

    Set-Content $token "x"
    $null = Invoke-Sync
    Check (($script:registered -join ",") -eq "snapshot-task.ps1,news-task.ps1,model-promote-task.ps1,captures-task.ps1") "once the token exists the token tasks are registered (the token itself is only read for its existence)"
    Check ((Get-Content -Raw $token).Trim() -eq "x") "the token file is untouched"

    Set-Content (Join-Path $scripts "news-task.ps1") "# news-task.ps1 v2"
    $null = Invoke-Sync
    Check ($script:registered.Count -eq 5 -and $script:registered[4] -eq "news-task.ps1") "a task made by an older version of its script is updated, alone"
    Check (@($script:log | Where-Object { $_ -match "news evidence.*older version" }).Count -eq 1) "and the log says why"
    $null = Invoke-Sync
    Check ($script:registered.Count -eq 5) "and not again"

    Set-Content (Join-Path $scripts "hidden-launch.vbs") "' v2"
    $null = Invoke-Sync
    Check ($script:registered.Count -eq 9) "a change to the shared launcher updates every task"

    # A task the owner removed on purpose stays removed; Register by hand brings it back.
    Set-TaskRemoved $repo "OnTheClock Sleeper snapshot"
    $script:exist.Remove("snapshot-task.ps1")
    $before = $script:registered.Count
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before) "a task removed on purpose is not registered again"
    Check ((Test-TaskRemoved $repo "OnTheClock Sleeper snapshot")) "its marker is there"
    Clear-TaskRemoved $repo "OnTheClock Sleeper snapshot"
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before + 1 -and $script:registered[$before] -eq "snapshot-task.ps1") "registering by hand clears the marker, and the tick keeps it registered"
    Check ((Get-ChildItem (Join-Path $repo "data/tasks/removed") -ErrorAction SilentlyContinue | Measure-Object).Count -eq 0) "no marker is left over"

    # A task deleted by hand in Task Scheduler (no marker) comes back.
    $script:exist.Remove("news-task.ps1")
    $before = $script:registered.Count
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before + 1) "a task that went missing without a marker is registered again"

    # A failing registration never stops the others, and is tried again next time.
    Set-Content (Join-Path $scripts "snapshot-task.ps1") "# snapshot v2"
    Set-Content (Join-Path $scripts "captures-task.ps1") "# captures v2"
    $script:fail = @("snapshot-task.ps1")
    $before = $script:registered.Count
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before + 1 -and $script:registered[$before] -eq "captures-task.ps1") "a task whose script fails does not stop the next one"
    Check (@($script:log | Where-Object { $_ -match "Sleeper snapshot.*not registered.*code 1" }).Count -ge 1) "the failure is logged"
    $script:fail = @()
    $before = $script:registered.Count
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before) "a failed registration is not tried again at the very next tick"
    $failedFile = Join-Path (Get-TaskStateDir $repo "failed") ("{0}.txt" -f (Get-TaskSlug "OnTheClock Sleeper snapshot"))
    Check (Test-Path $failedFile) "its failure is noted"
    (Get-Item $failedFile).LastWriteTime = (Get-Date).AddHours(-2)
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before + 1 -and $script:registered[$before] -eq "snapshot-task.ps1") "after an hour it is tried again"
    Check (-not (Test-Path $failedFile)) "and the note goes once it works"
    Set-Content (Join-Path $scripts "snapshot-task.ps1") "# snapshot v2b"
    $script:fail = @("snapshot-task.ps1")
    $null = Invoke-Sync
    $script:fail = @()
    Set-Content (Join-Path $scripts "snapshot-task.ps1") "# snapshot v2c"
    $before = $script:registered.Count
    $null = Invoke-Sync
    Check ($script:registered.Count -eq $before + 1) "a changed script is tried at once, even inside the hour"

    # Only a plain task script file name from the list is ever joined onto the folder.
    $evil = Join-Path $root "evil deploy"
    New-Item -ItemType Directory -Force -Path $evil | Out-Null
    Copy-Item (Join-Path $deploy "pc-tasks-lib.ps1") $evil
    Set-Content (Join-Path $root "x.ps1") "# outside"
    Set-Content (Join-Path $evil "pc-tasks.json") '{"runner": "r", "tasks": [{"name": "Evil one", "script": "..\\x.ps1"}, {"name": "Evil two", "script": "sub/news-task.ps1"}, {"name": "Evil three", "script": "C:\\x-task.ps1"}, {"name": "Evil four", "script": "x.ps1"}]}'
    $script:evilRan = 0
    $evilLog = [System.Collections.Generic.List[string]]::new()
    $null = Sync-PcTasks -ScriptDir $evil -RepoRoot $repo -TokenFile $token -TaskExists { param($n) $false } -Register { param($p) $script:evilRan++; return 0 } -OnLog { param($l) $evilLog.Add($l) }
    Check ($script:evilRan -eq 0 -and @($evilLog | Where-Object { $_ -match "not a plain task script file name" }).Count -eq 4) "a script entry with a folder, .. or a drive is skipped and logged"

    $thrower = { param($path) throw "stand-in: scheduler refused" }
    Set-Content (Join-Path $scripts "snapshot-task.ps1") "# snapshot v3"
    $caught = $false
    try { $null = Sync-PcTasks -ScriptDir $scripts -RepoRoot $repo -TokenFile $token -TaskExists $exists -Register $thrower -OnLog $logger } catch { $caught = $true }
    Check (-not $caught) "a registration that throws never reaches the caller"

    $caught = $false
    try { $lines = Sync-PcTasks -ScriptDir (Join-Path $root "nowhere") -RepoRoot $repo -TokenFile $token -TaskExists $exists -Register $register -OnLog $logger } catch { $caught = $true }
    Check (-not $caught -and @($lines).Count -eq 1) "a missing task list is reported, not thrown"

    # --------------------------------------------------------- Add-WaitingJobs
    $data = Join-Path $root "data2"
    $source = Join-Path $root "pc-jobs"
    New-Item -ItemType Directory -Force -Path $source, (Join-Path $data "sleeper-big") | Out-Null
    foreach ($n in "a", "b") {
        Set-Content (Join-Path $source "$n.json") ('{"id": "' + $n + '", "command": "predict train", "args": {"out": "models-' + $n + '"}}')
    }
    Set-Content (Join-Path $source "c.json") '{"id": "c", "command": "bad"}'
    $script:checked = [System.Collections.Generic.List[string]]::new()
    $check = { param($path) $script:checked.Add((Split-Path $path -Leaf)); if ((Split-Path $path -Leaf) -eq "c.json") { return @{ Code = 2; Err = "not allowed" } }; return @{ Code = 0; Err = "" } }

    $first = Add-WaitingJobs -JobsSource $source -Data $data -Check $check -RespectStop
    Check ($first.Added -eq 2 -and $first.Bad.Count -eq 1 -and $first.Bad[0] -match "not allowed") "two jobs are queued, the refused one is named"
    $queue = Join-Path $data "jobs/queue"
    Check ((@(Get-ChildItem $queue -Filter *.json | Sort-Object LastWriteTime | ForEach-Object { $_.Name }) -join ",") -eq "a.json,b.json") "queued oldest name first"
    Check ((Get-Item (Join-Path $queue "a.json")).LastWriteTime -lt (Get-Date).AddMinutes(-5)) "and old enough for the runner to take them"
    Check (-not (Test-Path (Join-Path $queue "a.json.tmp"))) "no half-copied file is left"
    $second = Add-WaitingJobs -JobsSource $source -Data $data -Check $check -RespectStop
    Check ($second.Added -eq 0 -and $second.Known -eq 2) "the next tick queues nothing new"
    New-Item -ItemType Directory -Force -Path (Join-Path $data "jobs/done") | Out-Null
    Move-Item (Join-Path $queue "a.json") (Join-Path $data "jobs/done/a.json")
    Move-Item (Join-Path $queue "b.json") (Join-Path $data "jobs/done/b.json")
    $third = Add-WaitingJobs -JobsSource $source -Data $data -Check $check -RespectStop
    Check ($third.Added -eq 0 -and (@(Get-ChildItem $queue -Filter *.json).Count -eq 0)) "and not after they ran: exactly once over three ticks"

    New-Item -ItemType Directory -Force -Path (Join-Path $data "jobs/superseded") | Out-Null
    Set-Content (Join-Path $source "e.json") '{"id": "e", "command": "predict train", "args": {"out": "models-e"}}'
    Set-Content (Join-Path $data "jobs/superseded/e.json") "set aside"
    $aside = Add-WaitingJobs -JobsSource $source -Data $data -Check $check -RespectStop
    Check ($aside.Added -eq 0 -and $aside.Known -eq 3 -and -not (Test-Path (Join-Path $queue "e.json"))) "a job set aside as superseded is not queued again"
    Remove-Item (Join-Path $source "e.json")

    Set-Content (Join-Path $source "d.json") '{"id": "d", "command": "predict train", "args": {"out": "models-d"}}'
    New-Item -ItemType Directory -Force -Path (Join-Path $data "jobs") | Out-Null
    Set-Content (Join-Path $data "jobs/STOP") "stop"
    $stopped = Add-WaitingJobs -JobsSource $source -Data $data -Check $check -RespectStop
    Check ($stopped.Added -eq 0 -and $stopped.Skipped -match "STOP" -and -not (Test-Path (Join-Path $queue "d.json"))) "nothing is queued while STOP exists (the tick)"
    $byHand = Add-WaitingJobs -JobsSource $source -Data $data -Check $check
    Check ($byHand.Added -eq 1 -and $byHand.Stopped) "home-setup still queues, and is told STOP is there"
    Remove-Item (Join-Path $data "jobs/STOP")

    $bare = Join-Path $root "data3"
    New-Item -ItemType Directory -Force -Path $bare | Out-Null
    $none = Add-WaitingJobs -JobsSource $source -Data $bare -Check $check -RespectStop
    Check ($none.Added -eq 0 -and $none.Skipped -match "sleeper-big") "without the training drafts nothing is queued"

    # --------------------------------------------------------- the tick's housekeeping
    $tick = Join-Path $deploy "job-runner-task.ps1"
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($tick, [ref]$null, [ref]$null)
    foreach ($name in "Get-ModelsTokenFile", "Invoke-Housekeeping") {
        $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name }, $true)
        . ([scriptblock]::Create($definition.Extent.Text))
    }
    $tickRepo = Join-Path $root "tick repo"
    $Data = Join-Path $tickRepo "data"
    $RepoRoot = $tickRepo
    $Checkout = Join-Path $root "tick runner copy"
    $VenvPython = "stand-in python"
    $Log = "stand-in log"
    New-Item -ItemType Directory -Force -Path (Join-Path $Data "sleeper-big"), (Join-Path $Checkout "deploy/pc-jobs") | Out-Null
    $tickDeploy = Join-Path $Checkout "deploy"
    foreach ($file in "pc-tasks.json", "pc-tasks-lib.ps1") { Copy-Item (Join-Path $deploy $file) $tickDeploy }
    Set-Content (Join-Path $tickDeploy "hidden-launch.vbs") "' v1"
    foreach ($entry in $listed) { Set-Content (Join-Path $tickDeploy $entry.script) "# $($entry.script)" }
    Set-Content (Join-Path $tickDeploy "pc-jobs/x.json") '{"id": "x", "command": "predict train", "args": {"out": "models-x"}}'
    $script:tickLog = [System.Collections.Generic.List[string]]::new()
    function Write-Log([string]$text) { $script:tickLog.Add($text) }
    $script:ran = [System.Collections.Generic.List[string]]::new()
    $reg = { param($path) $script:ran.Add((Split-Path $path -Leaf)); return 0 }
    $okCheck = { param($path) return @{ Code = 0; Err = "" } }
    $none = { param($name) return $false }
    $stdUser = $env:USERPROFILE
    Invoke-Housekeeping -ScriptDir $tickDeploy -TaskExists $none -Register $reg -Check $okCheck
    Check ($script:ran.Count -eq 2) "the tick registers the tasks that need no token ($($script:ran.Count))"
    Check ((Test-Path (Join-Path $Data "jobs/queue/x.json"))) "and queues the waiting job"
    Check (@($script:tickLog | Where-Object { $_ -match "queued 1 waiting job" }).Count -eq 1) "and logs it"

    Remove-Item (Join-Path $Data "jobs/queue/x.json")
    New-Item -ItemType Directory -Force -Path (Join-Path $Data "tasks") | Out-Null
    Set-Content (Join-Path $Data "tasks/OFF") "off"
    $script:ran.Clear()
    Invoke-Housekeeping -ScriptDir $tickDeploy -TaskExists $none -Register $reg -Check $okCheck
    Check ($script:ran.Count -eq 0 -and -not (Test-Path (Join-Path $Data "jobs/queue/x.json"))) "data\tasks\OFF switches both off"
    Remove-Item (Join-Path $Data "tasks/OFF")

    $boom = { param($path) throw "stand-in: boom" }
    $caught = $false
    try { Invoke-Housekeeping -ScriptDir $tickDeploy -TaskExists $none -Register $boom -Check $boom } catch { $caught = $true }
    Check (-not $caught) "a failing registration and a failing job check never stop the tick"
    $caught = $false
    try { Invoke-Housekeeping -ScriptDir (Join-Path $root "no such copy") -TaskExists $none -Register $reg -Check $okCheck } catch { $caught = $true }
    Check (-not $caught) "a runner copy without the task list is skipped quietly"

    # The tick never re-registers its own task and calls housekeeping on both paths.
    $tickText = Get-Content -Raw $tick
    Check ((@([regex]::Matches($tickText, "Invoke-Housekeeping")).Count) -ge 3) "the tick runs housekeeping with and without a runner of someone else's"
    Check ($tickText -notmatch "NewToken") "the tick never asks for a new token"
    Check ($tickText -notmatch 'Register-ScheduledTask[^\n]*\n[^\n]*Invoke-Housekeeping') "housekeeping is not part of Register"

    # --------------------------------------------------------- the daily tasks' program
    if (-not $onWindows) {
        $logLines = [System.Collections.Generic.List[string]]::new()
        $say = { param($t) $logLines.Add($t) }
        $runnerCopy = Join-Path $root "exe runner"
        $clone = Join-Path $root "exe clone"
        function New-StandIn([string]$Where, [string]$Body) {
            $dir = Join-Path $Where "backend/.venv/bin"
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
            $path = Join-Path $dir "ontheclock"
            [IO.File]::WriteAllText($path, "#!/bin/sh`n$Body`n")
            & chmod +x $path
            return $path
        }
        $cloneExe = New-StandIn $clone 'echo "clone ran: $@"'
        $runnerExe = New-StandIn $runnerCopy 'echo "runner ran: $@"'
        $got = Resolve-OntheclockExe -RepoRoot $clone -RunnerCheckout $runnerCopy -ProbeArguments @("news", "collect", "--help") -OnLog $say
        Check ($got -eq $runnerExe) "the daily task uses the runner copy's ontheclock when it starts"
        $null = New-StandIn $runnerCopy 'echo "mid-install" >&2; exit 3'
        $got = Resolve-OntheclockExe -RepoRoot $clone -RunnerCheckout $runnerCopy -ProbeArguments @("news", "collect", "--help") -OnLog $say
        Check ($got -eq $cloneExe -and @($logLines | Where-Object { $_ -match "does not start.*clone" }).Count -eq 1) "with a broken runner copy it uses the clone's, and says so"
        $got = Resolve-OntheclockExe -RepoRoot $clone -RunnerCheckout (Join-Path $root "no runner") -ProbeArguments @("x") -OnLog $say
        Check ($got -eq $cloneExe) "with no runner copy yet it uses the clone's"
        $got = Resolve-OntheclockExe -RepoRoot (Join-Path $root "no clone") -RunnerCheckout (Join-Path $root "no runner") -ProbeArguments @("x") -OnLog $say
        Check ($got -eq "") "with neither it returns nothing"

        # The real news and snapshot scripts, -Action Run, on stand-ins.
        foreach ($case in @(@("news-task.ps1", "news", "news collect"), @("snapshot-task.ps1", "snapshots", "sleeper snapshot"))) {
            $file = Join-Path $deploy $case[0]
            $runRepo = Join-Path $root "run repo $($case[1])"
            $runRunner = Join-Path $root "run runner $($case[1])"
            $null = New-StandIn $runRepo 'echo "clone ran: $@"'
            $null = New-StandIn $runRunner 'echo "runner ran: $@"'
            & pwsh -NoProfile -File $file -Action Run -RepoRoot $runRepo -RunnerCheckout $runRunner | Out-Null
            $taskLog = Join-Path $runRepo "data/$($case[1])/task.log"
            $text = Get-Content -Raw $taskLog
            Check ($LASTEXITCODE -eq 0 -and $text -match "runner ran: $($case[2]) --out") "$($case[0]) -Action Run runs the runner copy and logs its output in data\$($case[1])"
            $null = New-StandIn $runRunner 'exit 5'
            & pwsh -NoProfile -File $file -Action Run -RepoRoot $runRepo -RunnerCheckout $runRunner | Out-Null
            $text = Get-Content -Raw $taskLog
            Check ($LASTEXITCODE -eq 0 -and $text -match "does not start" -and $text -match "clone ran: $($case[2]) --out") "$($case[0]) falls back to the clone and logs why"
            $null = New-StandIn $runRepo 'echo "failing" ; exit 4'
            & pwsh -NoProfile -File $file -Action Run -RepoRoot $runRepo -RunnerCheckout (Join-Path $root "none") | Out-Null
            Check ($LASTEXITCODE -eq 4) "$($case[0]) -Action Run returns the command's exit code"
            & pwsh -NoProfile -File $file -Action Run -RepoRoot (Join-Path $root "nowhere") -RunnerCheckout (Join-Path $root "none") | Out-Null
            Check ($LASTEXITCODE -eq 1) "$($case[0]) -Action Run with no backend fails with exit 1"
        }
    }
} finally {
    Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
}

if ($script:failures.Count) { Write-Output "$($script:failures.Count) check(s) failed"; exit 1 }
Write-Output "all pc-tasks checks passed"
exit 0
