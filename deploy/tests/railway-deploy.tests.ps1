<#
.SYNOPSIS
Runs deploy/railway-deploy.ps1 against stand-ins for the Railway CLI, npm and node, and
checks what it does: it deploys only when the service's settings match
.railway/railway.ts, applies them only when asked, and stops before uploading
otherwise. Nothing here reaches Railway. Runs in CI on Linux (bash stand-ins); exits 1
on any failed check.
#>
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$source = (Resolve-Path (Join-Path $PSScriptRoot "../railway-deploy.ps1")).Path
$failures = [System.Collections.Generic.List[string]]::new()

function New-Sandbox {
    # A throwaway repository holding the deploy script and .railway/package.json, and a
    # bin folder of stand-ins that log each call and answer from a script of exit codes.
    param([string]$CliVersion = "railway 5.80.5", [int[]]$PlanExits = @(0), [string]$InstalledSdk = "3.22.0", [int]$ApplyExit = 0, [string]$PlanText = "Plan: 0 to add, 1 to change, 0 to destroy")
    $root = Join-Path ([IO.Path]::GetTempPath()) ("otc-deploy-test-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    $repo = Join-Path $root "repo"
    $bin = Join-Path $root "bin"
    New-Item -ItemType Directory -Path (Join-Path $repo "deploy"), (Join-Path $repo ".railway"), $bin | Out-Null
    Copy-Item $source (Join-Path $repo "deploy/railway-deploy.ps1")
    Set-Content (Join-Path $repo ".railway/package.json") '{"dependencies": {"railway": "3.22.0"}}'
    if ($InstalledSdk) {
        $sdk = Join-Path $repo ".railway/node_modules/railway"
        New-Item -ItemType Directory -Path $sdk | Out-Null
        Set-Content (Join-Path $sdk "package.json") ('{"version": "' + $InstalledSdk + '"}')
    }
    Set-Content (Join-Path $repo ".gitignore") "node_modules/"
    git -C $repo init -q
    git -C $repo -c user.name=t -c user.email=t@example.invalid add -A
    git -C $repo -c user.name=t -c user.email=t@example.invalid commit -q -m init

    $log = Join-Path $root "calls.log"
    Set-Content (Join-Path $root "plan-exits") ($PlanExits -join "`n")
    Set-Content (Join-Path $root "plan-text") $PlanText
    $railway = @"
#!/usr/bin/env bash
echo "railway `$*" >> '$log'
# Keep what an upload would have sent of the bundle, for the checks to read.
if [ "`$1" = up ]; then rm -rf '$root/uploaded'; cp -r "`$2/deploy/bundle" '$root/uploaded'; fi
case "`$1 `$2" in
  "--version "*) echo '$CliVersion' ;;
  "config plan")
    cat '$root/plan-text'
    echo 'Checking for updates' >&2
    code=`$(head -n1 '$root/plan-exits'); sed -i 1d '$root/plan-exits'; exit `${code:-1} ;;
  "config apply") exit $ApplyExit ;;
esac
exit 0
"@
    $npm = "#!/usr/bin/env bash`necho ""npm `$*"" >> '$log'`nexit 0`n"
    $node = "#!/usr/bin/env bash`necho v22.20.0`n"
    foreach ($stub in @(@{ Name = "railway"; Body = $railway }, @{ Name = "npm"; Body = $npm }, @{ Name = "node"; Body = $node })) {
        $path = Join-Path $bin $stub.Name
        [IO.File]::WriteAllText($path, $stub.Body.Replace("`r`n", "`n"))
        chmod +x $path
    }
    return [pscustomobject]@{ Root = $root; Repo = $repo; Bin = $bin; Log = $log }
}

function Invoke-Deploy {
    param($Sandbox, [string[]]$Arguments = @())
    $savedPath = $env:PATH
    $env:PATH = $Sandbox.Bin + [IO.Path]::PathSeparator + $env:PATH
    try {
        $output = & pwsh -NoProfile -NonInteractive -File (Join-Path $Sandbox.Repo "deploy/railway-deploy.ps1") @Arguments 2>&1 | Out-String
        $exit = $LASTEXITCODE
    }
    finally { $env:PATH = $savedPath }
    $calls = if (Test-Path $Sandbox.Log) { @(Get-Content $Sandbox.Log) } else { @() }
    return [pscustomobject]@{ Exit = $exit; Output = $output; Calls = $calls }
}

function Check {
    param([string]$Name, [scriptblock]$Setup, [string[]]$Arguments, [scriptblock]$Expect)
    $sandbox = & $Setup
    try {
        $result = Invoke-Deploy $sandbox $Arguments
        $problems = @(& $Expect $result)
        if ($problems.Count -gt 0) {
            $failures.Add("$Name`n  " + ($problems -join "`n  ") + "`n  calls: " + ($result.Calls -join " | ") + "`n  output: " + $result.Output)
            Write-Host "FAIL $Name"
        }
        else { Write-Host "ok   $Name" }
    }
    finally { Remove-Item -Recurse -Force $sandbox.Root -ErrorAction SilentlyContinue }
}

function Uploaded($r) { @($r.Calls | Where-Object { $_ -like "railway up *" }).Count -gt 0 }
function Called($r, [string]$pattern) { @($r.Calls | Where-Object { $_ -like $pattern }).Count }

Check "settings match: plans, then uploads" { New-Sandbox -PlanExits 0 } @() {
    param($r)
    if ($r.Exit -ne 0) { "exit $($r.Exit), expected 0" }
    if ((Called $r "railway config plan --detailed-exit-code") -ne 1) { "expected one plan" }
    if (-not (Uploaded $r)) { "expected railway up" }
    if (Called $r "railway config apply*") { "applied without -ApplyConfig" }
    if (Called $r "npm *") { "reinstalled an SDK that was already the pinned version" }
}

Check "settings differ: stops before uploading" { New-Sandbox -PlanExits 2 } @() {
    param($r)
    if ($r.Exit -eq 0) { "exit 0, expected a failure" }
    if (Uploaded $r) { "uploaded although the service differs from the file" }
    if (Called $r "railway config apply*") { "applied without -ApplyConfig" }
    if ($r.Output -notmatch "ApplyConfig") { "the message does not say how to apply" }
}

Check "settings differ with -ApplyConfig: applies, re-plans, uploads" { New-Sandbox -PlanExits 2, 0 } @("-ApplyConfig") {
    param($r)
    if ($r.Exit -ne 0) { "exit $($r.Exit), expected 0" }
    if ((Called $r "railway config apply") -ne 1) { "expected one interactive apply (no --yes)" }
    if ((Called $r "railway config plan*") -ne 2) { "expected a plan before and after the apply" }
    if (-not (Uploaded $r)) { "expected railway up" }
}

Check "apply cancelled: nothing is uploaded" { New-Sandbox -PlanExits 2, 0 -ApplyExit 1 } @("-ApplyConfig") {
    param($r)
    if ($r.Exit -eq 0) { "exit 0, expected a failure" }
    if (Uploaded $r) { "uploaded after a failed apply" }
}

Check "still differs after the apply: nothing is uploaded" { New-Sandbox -PlanExits 2, 2 } @("-ApplyConfig") {
    param($r)
    if ($r.Exit -eq 0) { "exit 0, expected a failure" }
    if (Uploaded $r) { "uploaded although the service still differs" }
}

Check "plan errors (not linked, file broken): nothing is uploaded" { New-Sandbox -PlanExits 1 } @("-ApplyConfig") {
    param($r)
    if ($r.Exit -eq 0) { "exit 0, expected a failure" }
    if (Uploaded $r) { "uploaded after a failed plan" }
    if (Called $r "railway config apply*") { "applied after a failed plan" }
}

# What the live service's first plan showed before the volume was declared.
$detachPlan = @"
Plan: 0 to add, 3 to change, 0 to destroy
  ~ Update OnTheClock volumeAttachments.ontheclock-volume.mountPath, volumeAttachments.ontheclock-volume.volume
    └ volumeAttachments.ontheclock-volume.mountPath ("/data" → null)
! 1 destructive change(s) will remove Railway resources or variables.
"@

Check "a plan that detaches the volume: never applied, nothing uploaded" { New-Sandbox -PlanExits 2, 0 -PlanText $detachPlan } @("-ApplyConfig") {
    param($r)
    if ($r.Exit -eq 0) { "exit 0, expected a failure" }
    if (Called $r "railway config apply*") { "applied a destructive plan" }
    if (Uploaded $r) { "uploaded after a destructive plan" }
    if ($r.Output -notmatch "remove or detach") { "the message does not say what is wrong" }
}

Check "CLI too old for the config: stops" { New-Sandbox -CliVersion "railway 5.40.0" } @() {
    param($r)
    if ($r.Exit -eq 0) { "exit 0, expected a failure" }
    if (Uploaded $r) { "uploaded with a CLI that cannot read the config" }
    if ($r.Output -notmatch "too old") { "the message does not say the CLI is too old" }
}

Check "SDK missing or another version: installs the pinned one from the lock file" { New-Sandbox -InstalledSdk "3.10.0" } @() {
    param($r)
    if ($r.Exit -ne 0) { "exit $($r.Exit), expected 0" }
    if ((Called $r "npm ci --prefix *") -ne 1) { "expected npm ci" }
    if (-not (Uploaded $r)) { "expected railway up" }
}

Check "-SkipConfigCheck: no plan, uploads" { New-Sandbox -PlanExits 2 } @("-SkipConfigCheck") {
    param($r)
    if ($r.Exit -ne 0) { "exit $($r.Exit), expected 0" }
    if (Called $r "railway config *") { "checked the config although told to skip" }
    if (-not (Uploaded $r)) { "expected railway up" }
}

function Uploaded-File($Sandbox, [string]$name) {
    $path = Join-Path $Sandbox.Root "uploaded/$name"
    if (Test-Path $path) { (Get-Content $path -Raw) } else { $null }
}

# The bundle checks need the sandbox after the run, so they keep it themselves.
function Check-Bundle {
    param([string]$Name, [string[]]$Arguments, [scriptblock]$Expect)
    $sandbox = New-Sandbox -PlanExits 0
    try {
        $models = Join-Path $sandbox.Root "models-x"
        New-Item -ItemType Directory -Path $models | Out-Null
        Set-Content (Join-Path $models "adp.json") "{}"
        $result = Invoke-Deploy $sandbox ($Arguments | ForEach-Object { $_.Replace("MODELS", $models) })
        $head = (git -C $sandbox.Repo rev-parse HEAD).Trim()
        $problems = @(& $Expect $result $sandbox $head)
        if ($problems.Count -gt 0) {
            $failures.Add("$Name`n  " + ($problems -join "`n  ") + "`n  output: " + $result.Output)
            Write-Host "FAIL $Name"
        }
        else { Write-Host "ok   $Name" }
    }
    finally { Remove-Item -Recurse -Force $sandbox.Root -ErrorAction SilentlyContinue }
}

Check-Bundle "with -Models: the bundle has the models, a MANIFEST and the commit" @("-Models", "MODELS") {
    param($r, $s, $head)
    if ($r.Exit -ne 0) { "exit $($r.Exit), expected 0" }
    if (-not (Test-Path (Join-Path $s.Root "uploaded/models/adp.json"))) { "the models were not uploaded" }
    if ((Uploaded-File $s "MANIFEST") -ne "models`n") { "MANIFEST should list models alone: '$(Uploaded-File $s "MANIFEST")'" }
    if ((Uploaded-File $s "commit") -ne "$head`n") { "commit file should hold the full commit id" }
    if ((Uploaded-File $s "DEPLOY_ID") -notmatch '^\d{8}T\d{6}-[0-9a-f]{32}\n$') { "DEPLOY_ID should be a time and a random id" }
}

Check-Bundle "code only: no MANIFEST (the server keeps its models), says so" @() {
    param($r, $s, $head)
    if ($r.Exit -ne 0) { "exit $($r.Exit), expected 0" }
    if (Test-Path (Join-Path $s.Root "uploaded/MANIFEST")) { "a code-only deploy must not replace the kept bundle" }
    if (Test-Path (Join-Path $s.Root "uploaded/DEPLOY_ID")) { "a code-only deploy has no DEPLOY_ID" }
    if ((Uploaded-File $s "commit") -ne "$head`n") { "commit file should hold the full commit id" }
    if ($r.Output -notmatch "code only") { "no warning that only the code is deployed" }
}

# Windows PowerShell 5.1 reads a file without a byte-order mark as the ANSI code page,
# so any non-ASCII character in the script would be misread there.
$nonAscii = @([IO.File]::ReadAllBytes($source) | Where-Object { $_ -gt 127 }).Count
if ($nonAscii -gt 0) { $failures.Add("railway-deploy.ps1 has $nonAscii non-ASCII bytes") } else { Write-Host "ok   the script is plain ASCII" }

if ($failures.Count -gt 0) {
    Write-Host ""
    $failures | ForEach-Object { Write-Host $_ }
    exit 1
}
Write-Host "all deploy script checks passed"
