<#
.SYNOPSIS
Deploys OnTheClock to Railway from this computer: the committed code, plus the models
and research findings that live only here (they are never committed: the repo is
public).

.DESCRIPTION
Copies the code at the current commit (git archive, so uncommitted edits are left out)
to a temporary folder, adds the bundle (models, research, the profile exclusion list)
under deploy\bundle, and uploads that folder with `railway up`. Railway builds
backend\Dockerfile from it. The temporary folder is deleted afterwards. The server
keeps the bundle on its volume, so the automatic deploys from CI (code only, see
deploy\ci-deploy.sh) keep serving these models until the next deploy from here.

Before uploading, it checks that the service's settings (Dockerfile path, health check,
restart policy, ...) match .railway\railway.ts with `railway config plan`. Railway
does not read that file when it deploys, so a change to it reaches the service only
through `railway config apply`: pass -ApplyConfig to run it here (it shows the changes
and asks before applying anything).

First time only: install the Railway CLI, then `railway login` and, in the repository
folder, `railway link` (pick the project and the service). See docs\DEPLOY.md.

.EXAMPLE
.\deploy\railway-deploy.ps1 -Models data\models-latest

.EXAMPLE
.\deploy\railway-deploy.ps1 -Models data\models-latest -ApplyConfig

.EXAMPLE
.\deploy\railway-deploy.ps1 -Models data\models-latest -Research data\research\2027-08 -Exclusions $HOME\.ontheclock\profile_exclusions
#>
[CmdletBinding()]
param(
    # Folder written by `ontheclock predict train --out`. Without it (and without -Research
    # and -Exclusions) only the code is deployed: the server keeps the models it has.
    [string]$Models,
    # Folder a research run filled. A deploy that brings any of -Models, -Research and
    # -Exclusions replaces all three on the server: leave one out and the server has none.
    [string]$Research,
    # The list `ontheclock sleeper exclude` writes. Past drafts are read only when it is set.
    [string]$Exclusions,
    # The Railway service to deploy to, by name or id. Default: the service this folder
    # is linked to (`railway link`), which is what `railway status` shows.
    [string]$Service,
    # When the service's settings differ from .railway\railway.ts, apply the file
    # (`railway config apply`, which shows the changes and asks first) instead of stopping.
    [switch]$ApplyConfig,
    # Deploy without checking the service's settings against .railway\railway.ts.
    # Only for a service other than the one the file declares.
    [switch]$SkipConfigCheck
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

# The CLI version .railway\railway.ts was generated and checked with. Older ones lack
# steps docs\DEPLOY.md gives (`config migrate cutover` arrived in 5.63.4).
$minimumCli = [version]"5.80.5"

function Invoke-ConfigPlan {
    # Prints the plan and returns its exit code. A plan that would remove or detach
    # anything (the volume holds every account) stops the script before -ApplyConfig
    # can apply it: such a change is made by hand, never by a deploy.
    # Continue: Windows PowerShell 5.1 turns a native command's stderr line into a
    # terminating error under Stop; $LASTEXITCODE carries the result either way.
    # UTF-8: the plan prints arrows, which 5.1 would otherwise decode with the console
    # code page.
    $ErrorActionPreference = "Continue"
    $savedEncoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.Encoding]::UTF8
        $output = @(railway config plan --detailed-exit-code 2>&1 | ForEach-Object { "$_" })
        $code = $LASTEXITCODE
    }
    finally { [Console]::OutputEncoding = $savedEncoding }
    $output | Write-Host
    if (($output -join "`n") -match '(?i)\b[1-9]\d*\s+(destructive|to destroy)|\bdetach|(\u2192|->)\s*null') {
        if ($code -ne 0) {
            throw "The plan above would remove or detach something on Railway (the /data volume holds every account). Nothing was applied or deployed. Fix .railway\railway.ts until ``railway config plan`` shows no such change (docs\DEPLOY.md, 'Railway settings')."
        }
    }
    return $code
}

function Assert-ServiceMatchesConfig {
    # Makes sure .railway\railway.ts can be evaluated: its SDK, pinned in
    # .railway\package.json, installed from the lock file into .railway\node_modules.
    $iac = [IO.Path]::Combine($repo, ".railway")
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
        throw "Node.js is not installed: ``railway config plan`` needs it to read .railway\railway.ts (docs\DEPLOY.md, step 1)."
    }
    $pinned = (Get-Content ([IO.Path]::Combine($iac, "package.json")) -Raw | ConvertFrom-Json).dependencies.railway
    $installedFile = [IO.Path]::Combine($iac, "node_modules", "railway", "package.json")
    $installed = if (Test-Path $installedFile) { (Get-Content $installedFile -Raw | ConvertFrom-Json).version } else { $null }
    if ($installed -ne $pinned) {
        Write-Host "Installing the Railway config SDK $pinned into .railway (from its lock file)..."
        npm ci --prefix $iac --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm ci in .railway failed (exit $LASTEXITCODE)." }
    }

    # Exit 0: the service matches the file. 2: it differs (the plan is printed). Other: error.
    $planExit = Invoke-ConfigPlan
    if ($planExit -eq 2 -and $ApplyConfig) {
        # Interactive on purpose: it shows the changes and asks, and it never makes a
        # destructive change without that confirmation.
        railway config apply
        if ($LASTEXITCODE -ne 0) { throw "railway config apply failed or was cancelled (exit $LASTEXITCODE). Nothing was deployed." }
        $planExit = Invoke-ConfigPlan
    }
    switch ($planExit) {
        0 { Write-Host "Service settings match .railway\railway.ts." }
        2 { throw "The service's settings differ from .railway\railway.ts (the plan above). Nothing was deployed. Read the plan, then run the script again with -ApplyConfig to apply it (docs\DEPLOY.md, 'Railway settings')." }
        default { throw "railway config plan failed (exit $planExit). Nothing was deployed. See docs\DEPLOY.md, 'If something goes wrong'." }
    }
}

Push-Location $repo
try {
    if (-not (Get-Command railway -ErrorAction SilentlyContinue)) {
        throw "The Railway CLI is not installed (see docs\DEPLOY.md, step 1)."
    }
    # Where this would go: the project, environment and service this folder is linked to.
    railway status
    if ($LASTEXITCODE -ne 0) {
        throw "This folder is not linked to a Railway project: run ``railway link`` here first (docs\DEPLOY.md, step 3)."
    }
    $cliText = (railway --version | Out-String)
    if ($cliText -match '(\d+)\.(\d+)\.(\d+)' -and [version]$Matches[0] -lt $minimumCli) {
        throw "Railway CLI $($Matches[0]) is too old for .railway\railway.ts; $minimumCli or newer is needed: ``npm install -g @railway/cli``."
    }
    if ($SkipConfigCheck) {
        Write-Warning "Not checking the service's settings against .railway\railway.ts (-SkipConfigCheck)."
    }
    else {
        Assert-ServiceMatchesConfig
    }
    $commit = (git rev-parse --short HEAD).Trim()
    $fullCommit = (git rev-parse HEAD).Trim()
    if (git status --porcelain --untracked-files=no) {
        Write-Warning "You have uncommitted changes. They are NOT deployed: only commit $commit is."
    }

    $staging = Join-Path ([IO.Path]::GetTempPath()) ("ontheclock-deploy-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Path $staging | Out-Null
    try {
        $archive = Join-Path $staging "code.tar"
        # autocrlf off: with Windows' default (true) the archive would carry CRLF line
        # endings, and the container's entrypoint script would not run.
        git -c core.autocrlf=false archive --format=tar -o $archive HEAD
        tar -xf $archive -C $staging
        Remove-Item $archive

        $bundle = Join-Path $staging "deploy\bundle"
        New-Item -ItemType Directory -Force -Path $bundle | Out-Null
        $brought = [System.Collections.Generic.List[string]]::new()
        foreach ($item in @(
                @{ Path = $Models; Name = "models"; Folder = $true },
                @{ Path = $Research; Name = "research"; Folder = $true },
                @{ Path = $Exclusions; Name = "profile_exclusions"; Folder = $false })) {
            if (-not $item.Path) { continue }
            $source = Resolve-Path $item.Path
            if ($item.Folder -and -not (Test-Path $source -PathType Container)) { throw "$($item.Path) is not a folder" }
            if (-not $item.Folder -and -not (Test-Path $source -PathType Leaf)) { throw "$($item.Path) is not a file" }
            Copy-Item -Recurse -Path $source -Destination (Join-Path $bundle $item.Name)
            Write-Host "bundle: $($item.Name) <- $source"
            $brought.Add($item.Name)
        }
        # The server keeps a bundle that has a MANIFEST on its volume, replacing the one
        # it kept before, and serves it after deploys that bring none (the automatic
        # deploys from CI). Without -Models, -Research or -Exclusions this is such a
        # deploy too: the server keeps what it has. docs\DEPLOY.md, "What a deploy
        # brings along".
        if ($brought.Count -gt 0) {
            [IO.File]::WriteAllText((Join-Path $bundle "MANIFEST"), (($brought -join "`n") + "`n"))
            # Copied to the volume once per deploy: a restart of this image must not
            # undo models uploaded since (deploy\model-promote-task.ps1).
            [IO.File]::WriteAllText((Join-Path $bundle "DEPLOY_ID"), ("{0:yyyyMMddTHHmmss}-{1}`n" -f (Get-Date).ToUniversalTime(), [guid]::NewGuid().ToString("N")))
        }
        else {
            Write-Warning "No -Models, -Research or -Exclusions: deploying the code only. The server keeps the models and findings the last deploy with them left on its volume."
        }
        # /healthz shows it, so a deploy can tell the new server is the one answering.
        [IO.File]::WriteAllText((Join-Path $bundle "commit"), "$fullCommit`n")
        $size = (Get-ChildItem $staging -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
        $target = if ($Service) { "service '$Service'" } else { "the linked service" }
        Write-Host ("Uploading commit {0} ({1:N1} MB) to {2}..." -f $commit, $size, $target)

        # --no-gitignore: the bundle sits where .gitignore keeps it out of the repo; the
        # folder holds only the commit's files and the bundle, so nothing else goes.
        $upArgs = @($staging, "--path-as-root", "--no-gitignore", "--ci", "--message", "commit $commit")
        if ($Service) { $upArgs += @("--service", $Service) }
        railway up @upArgs
        if ($LASTEXITCODE -ne 0) {
            throw "railway up failed (exit $LASTEXITCODE). If it says 'Service not found', run ``railway link`` and pick the project, environment and service again."
        }
        Write-Host "Deployed commit $commit."
    }
    finally {
        Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
    }
}
finally {
    Pop-Location
}
