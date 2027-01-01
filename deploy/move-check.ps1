<#
.SYNOPSIS
Read-only list of what lives only on this PC and must come along when you move to a new
one (docs/NEW_PC.md). Run it on the old PC before copying and on the new PC after.

.DESCRIPTION
For each item it prints OK or MISSING, the size and the date of the newest file. It also
prints the news evidence log's newest checkpoint as SEQ:HASH, the value to write down on
the old PC and give to `ontheclock news verify --expect` on the new one.

It changes nothing: no file is written, no task is touched, nothing is sent anywhere.
It never prints the contents of the models token or of the corpus salt, only whether they
are there and when they were written. The token is encrypted for one Windows user and
cannot be copied; see docs/NEW_PC.md.

Exit code 0 always, unless the repository folder is wrong (1): a MISSING line is a
report, not a failure (on a new PC everything is missing at first).

.EXAMPLE
powershell -ExecutionPolicy Bypass -File .\deploy\move-check.ps1
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "",
    # Folder holding .ontheclock (the corpus salt and the models token). Tests point it elsewhere.
    [string]$HomeDir = "",
    # Tests only: a script block that gets a task name and returns $true when the task exists.
    [scriptblock]$TaskProbe = $null
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

# Set here, not as parameter defaults: Windows PowerShell 5.1 started with -File leaves
# $PSScriptRoot empty while it works out the defaults.
if (-not $RepoRoot) { $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path }
if (-not $HomeDir) { $HomeDir = [Environment]::GetFolderPath("UserProfile") }
$RepoRoot = $RepoRoot.TrimEnd("\", "/")
$data = Join-Path $RepoRoot "data"
$keep = Join-Path $HomeDir ".ontheclock"
$onWindows = $PSVersionTable.PSEdition -ne "Core" -or $IsWindows

if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot "deploy") -PathType Container)) {
    Write-Output "$RepoRoot is not the OnTheClock folder (no deploy folder in it)."
    exit 1
}

$missing = 0

function Format-Size([long]$Bytes) {
    if ($Bytes -ge 1GB) { return ("{0:N1} GB" -f ($Bytes / 1GB)) }
    if ($Bytes -ge 1MB) { return ("{0:N1} MB" -f ($Bytes / 1MB)) }
    if ($Bytes -ge 1KB) { return ("{0:N0} KB" -f ($Bytes / 1KB)) }
    return "$Bytes bytes"
}

function Get-Files([string]$Path) {
    if (Test-Path -LiteralPath $Path -PathType Leaf) { return @(Get-Item -LiteralPath $Path -Force) }
    return @(Get-ChildItem -LiteralPath $Path -Recurse -File -Force -ErrorAction SilentlyContinue)
}

function Show-Item([string]$Label, [string]$Path, [string]$Note, [switch]$Optional) {
    # One line: OK or MISSING, what it is, how big, how new. Reads sizes and dates only.
    if (-not (Test-Path -LiteralPath $Path)) {
        if ($Optional) { Write-Output ("absent   {0}  (optional: may be skipped in a move)" -f $Label); return }
        $script:missing++
        Write-Output ("MISSING  {0}" -f $Label)
        return
    }
    $files = @(Get-Files $Path)
    if ($files.Count -eq 0) {
        Write-Output ("OK       {0}  (empty)" -f $Label)
        return
    }
    $total = [long](($files | Measure-Object -Property Length -Sum).Sum)
    $newest = ($files | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime
    $line = "OK       {0}  {1} file(s), {2}, newest {3:yyyy-MM-dd HH:mm}" -f $Label, $files.Count, (Format-Size $total), $newest
    if ($Note) { $line += "  " + $Note }
    Write-Output $line
}

function Get-Checkpoint([string]$NewsDir) {
    # The newest daily checkpoint of the evidence log, "SEQ:HASH", or "" when there is none.
    $file = Join-Path $NewsDir "digests.jsonl"
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { return "" }
    # The newest line that is a whole checkpoint: a last line cut off by a crash mid-write is
    # ignored, as the evidence store itself ignores it.
    $lines = @(Get-Content -LiteralPath $file -ErrorAction SilentlyContinue | Where-Object { $_.Trim() })
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        try { $digest = $lines[$i] | ConvertFrom-Json } catch { continue }
        $names = @($digest.PSObject.Properties.Name)
        if (($names -notcontains "throughSeq") -or ($names -notcontains "headHash")) { continue }
        if ("$($digest.headHash)" -notmatch '^[0-9a-f]{64}$') { continue }
        if ("$($digest.throughSeq)" -notmatch '^[0-9]+$') { continue }
        return ("{0}:{1}" -f $digest.throughSeq, $digest.headHash)
    }
    return ""
}

Write-Output "Move check for $RepoRoot (read-only; nothing is changed or printed that is secret)"
Write-Output ""
Write-Output "Folders to copy (docs\NEW_PC.md says which can be skipped)"
Show-Item "data\news (evidence log: never run the news task on two PCs)" (Join-Path $data "news") ""
Show-Item "data\snapshots (dated Sleeper copies)" (Join-Path $data "snapshots") ""
Show-Item "data\server-captures (copies of the server's captures)" (Join-Path $data "server-captures") ""
$models = @()
if (Test-Path -LiteralPath $data -PathType Container) {
    $models = @(Get-ChildItem -LiteralPath $data -Directory -Filter "models-*" -Force -ErrorAction SilentlyContinue)
}
if ($models.Count -eq 0) {
    $missing++
    Write-Output "MISSING  data\models-* (trained models)"
} else {
    foreach ($m in $models) { Show-Item ("data\" + $m.Name) $m.FullName "" }
}
Show-Item "data\promote (model promote requests and records)" (Join-Path $data "promote") ""
Show-Item "data\jobs (job queue and records)" (Join-Path $data "jobs") "" -Optional
Show-Item "data\sleeper-big (crawled training drafts)" (Join-Path $data "sleeper-big") "" -Optional

Write-Output ""
Write-Output "Files in your user folder (.ontheclock)"
Show-Item ".ontheclock\corpus_salt (copy it: another salt gives other draft ids)" (Join-Path $keep "corpus_salt") ""
Show-Item ".ontheclock\models_token.dpapi (CANNOT be copied: make a new one)" (Join-Path $keep "models_token.dpapi") ""

Write-Output ""
Write-Output "Extension and tasks (made again by deploy\home-setup.ps1)"
Show-Item "clients\dist\extension (the unpacked extension Chrome loads)" (Join-Path $RepoRoot "clients\dist\extension\manifest.json") ""
$names = @()
try {
    $list = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot "pc-tasks.json") | ConvertFrom-Json
    $names = @(@($list.runner) + @($list.tasks | ForEach-Object { $_.name }))
} catch {
    Write-Output "UNKNOWN  the task list (deploy\pc-tasks.json could not be read)"
}
foreach ($name in $names) {
    if ($TaskProbe) {
        $has = [bool](& $TaskProbe $name)
    } elseif ($onWindows) {
        $has = [bool](Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)
    } else {
        Write-Output "UNKNOWN  task '$name' (scheduled tasks exist only on Windows)"
        continue
    }
    if ($has) { Write-Output "OK       task '$name'" } else { $missing++; Write-Output "MISSING  task '$name'" }
}

Write-Output ""
$checkpoint = Get-Checkpoint (Join-Path $data "news")
if ($checkpoint) {
    Write-Output "News log checkpoint (write it down on the old PC; on the new PC run"
    Write-Output "  ontheclock news verify --out data\news --expect $checkpoint ):"
    Write-Output $checkpoint
} else {
    Write-Output "News log checkpoint: none (no data\news\digests.jsonl, or it holds no checkpoint yet)."
}
Write-Output ""
if ($missing -eq 0) { Write-Output "Nothing is missing." } else { Write-Output "$missing item(s) missing. On the old PC that is worth a look; on a new PC it is the list still to copy or make." }
Write-Output "Nothing was changed."
exit 0
