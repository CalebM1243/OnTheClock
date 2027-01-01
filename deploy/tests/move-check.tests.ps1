<#
.SYNOPSIS
Checks deploy/move-check.ps1 on a made-up clone: everything there, one folder missing, an
empty evidence log, a path with an apostrophe and a space, nothing changed and no secret
printed, a wrong folder refused. Runs in CI on Linux; exits 1 on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$script = (Resolve-Path (Join-Path $PSScriptRoot "../move-check.ps1")).Path
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$ok, [string]$what) {
    if ($ok) { Write-Output "ok   $what" } else { Write-Output "FAIL $what"; $failures.Add($what) }
}

$root = Join-Path ([IO.Path]::GetTempPath()) ("otc-move-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
$repo = Join-Path $root "Caleb's repo"
$home1 = Join-Path $root "home dir"
$hash = ("ab" * 32)
$secretToken = "TOKENSECRETVALUE0123456789"
$secretSalt = "SALTSECRETVALUE9876543210"

function Write-File([string]$Path, [string]$Text) {
    New-Item -ItemType Directory -Force -Path (Split-Path $Path -Parent) | Out-Null
    [IO.File]::WriteAllText($Path, $Text)
}
function Build-Clone() {
    Write-File (Join-Path $repo "deploy/placeholder.txt") "x"
    Copy-Item (Join-Path $PSScriptRoot "../pc-tasks.json") (Join-Path $repo "deploy/pc-tasks.json") -Force
    Write-File (Join-Path $repo "data/news/evidence.jsonl") "{}`n"
    Write-File (Join-Path $repo "data/news/digests.jsonl") ("{`"day`":`"2027-01-01`",`"throughSeq`":3,`"headHash`":`"" + ("cd" * 32) + "`",`"prev`":`"x`",`"hash`":`"y`"}`n" +
        "{`"day`":`"2027-01-02`",`"throughSeq`":7,`"headHash`":`"$hash`",`"prev`":`"x`",`"hash`":`"y`"}`n")
    Write-File (Join-Path $repo "data/snapshots/a.json") "1234567"
    Write-File (Join-Path $repo "data/server-captures/b.json") "1"
    Write-File (Join-Path $repo "data/models-big-2026/model.json") "{}"
    Write-File (Join-Path $repo "data/promote/state/x.json") "{}"
    Write-File (Join-Path $repo "data/jobs/queue/j.json") "{}"
    Write-File (Join-Path $repo "data/sleeper-big/d1.json") "{}"
    Write-File (Join-Path $repo "clients/dist/extension/manifest.json") "{}"
    Write-File (Join-Path $home1 ".ontheclock/corpus_salt") $secretSalt
    Write-File (Join-Path $home1 ".ontheclock/models_token.dpapi") $secretToken
}
function Get-Tree([string]$Dir) {
    # Names, sizes and times of everything: equal before and after means nothing changed.
    return ((Get-ChildItem -LiteralPath $Dir -Recurse -Force | Sort-Object FullName |
        ForEach-Object { "{0}|{1}|{2}" -f $_.FullName, $(if ($_.PSIsContainer) { -1 } else { $_.Length }), $_.LastWriteTimeUtc.Ticks }) -join "`n")
}
$allTasks = { param($name) $true }
$noTasks = { param($name) $false }

try {
    Build-Clone

    # ---------------------------------------------------------- everything there
    $before = Get-Tree $root
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($LASTEXITCODE -eq 0) "exit code 0 when everything is there"
    Check (-not $out.Contains("MISSING")) "nothing is reported missing"
    Check ($out.Contains("Nothing is missing.")) "says nothing is missing"
    foreach ($item in "data\news", "data\snapshots", "data\server-captures", "data\models-big-2026", "data\promote", "data\jobs", "data\sleeper-big", "corpus_salt", "models_token.dpapi", "clients\dist\extension") {
        Check ($out.Contains($item)) "lists $item"
    }
    foreach ($task in "OnTheClock job runner", "OnTheClock model promote", "OnTheClock captures copy", "OnTheClock Sleeper snapshot", "OnTheClock news evidence") {
        Check ($out.Contains("task '$task'")) "lists the task $task"
    }
    Check ($out -match "newest \d{4}-\d{2}-\d{2} \d{2}:\d{2}") "shows the date of the newest file"
    Check ($out -match "7 bytes") "shows a size"
    Check ($out.Contains("7:$hash")) "prints the newest checkpoint as SEQ:HASH"
    Check (-not $out.Contains(("cd" * 32))) "an older checkpoint is not the one printed"
    Check (-not $out.Contains($secretToken)) "the token is never printed"
    Check (-not $out.Contains($secretSalt)) "the salt is never printed"
    Check ($out.Contains("CANNOT be copied")) "says the token cannot be copied"
    Check ((Get-Tree $root) -eq $before) "it changed nothing (names, sizes and times of every file)"
    Check ($out.Contains("Caleb's repo")) "a path with an apostrophe and a space is kept whole"

    # ---------------------------------------------------------- one folder missing
    Remove-Item -Recurse -Force (Join-Path $repo "data/snapshots")
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($LASTEXITCODE -eq 0) "a missing folder is a report, not a failure"
    Check ($out -match "MISSING\s+data\\snapshots") "the missing folder is named"
    Check ($out -match "OK\s+data\\news") "the others are still listed as OK"
    Check ($out.Contains("1 item(s) missing")) "counts one missing item"

    # ---------------------------------------------------------- tasks, models, token
    Remove-Item -Recurse -Force (Join-Path $repo "data/models-big-2026")
    Remove-Item -Force (Join-Path $home1 ".ontheclock/models_token.dpapi")
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $noTasks | Out-String)
    Check ($out -match "MISSING\s+data\\models-\*") "no models folder is reported"
    Check ($out -match "MISSING\s+\.ontheclock\\models_token\.dpapi") "a missing token file is reported"
    Check ($out -match "MISSING\s+task 'OnTheClock news evidence'") "a task that is not registered is reported"

    # ---------------------------------------------------------- empty log, no data folder
    Write-File (Join-Path $repo "data/news/evidence.jsonl") ""
    Remove-Item -Force (Join-Path $repo "data/news/digests.jsonl")
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($out.Contains("checkpoint: none")) "an empty log has no checkpoint and says so"
    Write-File (Join-Path $repo "data/news/digests.jsonl") "this is not json`n"
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($out.Contains("checkpoint: none")) "a damaged checkpoint file prints no checkpoint"
    Write-File (Join-Path $repo "data/news/digests.jsonl") "{`"throughSeq`":4,`"headHash`":`"short`"}`n"
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($out.Contains("checkpoint: none")) "a checkpoint with a bad hash is not printed"

    $good = "{`"throughSeq`":5,`"headHash`":`"$hash`"}"
    Write-File (Join-Path $repo "data/news/digests.jsonl") ($good + "`n" + "{`"throughSeq`":9,`"headHash`":`"ab")
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($LASTEXITCODE -eq 0) "a last line cut off mid-write still ends with exit 0"
    Check ($out.Contains("5:$hash") -and -not $out.Contains("9:ab")) "and the checkpoint before the cut line is the one printed"
    Write-File (Join-Path $repo "data/news/digests.jsonl") ($good + "`n" + "{`"throughSeq`"")
    $out = (& $script -RepoRoot $repo -HomeDir $home1 -TaskProbe $allTasks | Out-String)
    Check ($LASTEXITCODE -eq 0 -and $out.Contains("5:$hash")) "a last line that is not JSON falls back to the line before"

    Remove-Item -Recurse -Force (Join-Path $repo "data")
    $out = (& $script -RepoRoot $repo -HomeDir (Join-Path $root "nobody") -TaskProbe $allTasks | Out-String)
    Check ($LASTEXITCODE -eq 0) "a clone with no data folder at all still runs"
    Check ($out.Contains("MISSING  data\news")) "and lists the news log as missing"
    Check ($out -match "absent\s+data\\jobs" -and $out -match "absent\s+data\\sleeper-big") "data\jobs and data\sleeper-big are optional, not MISSING"
    Check (-not (Test-Path (Join-Path $repo "data"))) "it does not make the data folder"

    # ---------------------------------------------------------- wrong folder
    $other = Join-Path $root "elsewhere"
    New-Item -ItemType Directory -Path $other | Out-Null
    $out = (& $script -RepoRoot $other -HomeDir $home1 | Out-String)
    Check ($LASTEXITCODE -eq 1) "a folder that is not the clone gives exit code 1"
    Check ($out.Contains("is not the OnTheClock folder")) "and says so"

    # ---------------------------------------------------------- file rules
    $unguarded = @(Select-String -Path $script -Pattern '\$IsWindows' |
        Where-Object { $_.Line -notmatch '^\s*#' -and $_.Line -notmatch 'PSEdition -ne "Core" -or \$IsWindows' })
    Check ($unguarded.Count -eq 0) "the script reads `$IsWindows only after the edition check"
    $nonAscii = @([IO.File]::ReadAllBytes($script) | Where-Object { $_ -gt 127 }).Count
    Check ($nonAscii -eq 0) "the script is plain ASCII (Windows PowerShell 5.1 reads it as ANSI)"
    $writes = @(Select-String -Path $script -Pattern 'Set-Content|Add-Content|Out-File|Remove-Item|New-Item|Copy-Item|Move-Item|Register-|Unregister-|Invoke-WebRequest|Invoke-RestMethod')
    Check ($writes.Count -eq 0) "the script has no command that writes, deletes, registers or reaches the network"
} finally {
    Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
}

if ($failures.Count -gt 0) {
    Write-Output ""
    Write-Output "$($failures.Count) check(s) failed."
    exit 1
}
Write-Output ""
Write-Output "All checks passed."
exit 0
