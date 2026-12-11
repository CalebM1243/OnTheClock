<#
.SYNOPSIS
Deploys OnTheClock to Railway from this computer: the committed code, plus the models
and research findings that live only here (they are never committed: the repo is
public).

.DESCRIPTION
Copies the code at the current commit (git archive, so uncommitted edits are left out)
to a temporary folder, adds the bundle (models, research, the profile exclusion list)
under deploy\bundle, and uploads that folder with `railway up`. Railway builds
backend\Dockerfile from it. The temporary folder is deleted afterwards.

First time only: install the Railway CLI, then `railway login` and, in the repository
folder, `railway link` (pick the project and the service). See docs\DEPLOY.md.

.EXAMPLE
.\deploy\railway-deploy.ps1 -Models data\models-latest

.EXAMPLE
.\deploy\railway-deploy.ps1 -Models data\models-latest -Research data\research\2027-08 -Exclusions $HOME\.ontheclock\profile_exclusions
#>
[CmdletBinding()]
param(
    # Folder written by `ontheclock predict train --out`. Without it the server has no predictions.
    [string]$Models,
    # Folder a research run filled. Without it advice uses the projections alone.
    [string]$Research,
    # The list `ontheclock sleeper exclude` writes. Past drafts are read only when it is set.
    [string]$Exclusions,
    # The Railway service to deploy to (as named in the Railway project).
    [string]$Service = "ontheclock"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $repo
try {
    if (-not (Get-Command railway -ErrorAction SilentlyContinue)) {
        throw "The Railway CLI is not installed (see docs\DEPLOY.md, step 1)."
    }
    $commit = (git rev-parse --short HEAD).Trim()
    if (git status --porcelain --untracked-files=no) {
        Write-Warning "You have uncommitted changes. They are NOT deployed: only commit $commit is."
    }

    $staging = Join-Path ([IO.Path]::GetTempPath()) ("ontheclock-deploy-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Path $staging | Out-Null
    try {
        $archive = Join-Path $staging "code.tar"
        git archive --format=tar -o $archive HEAD
        tar -xf $archive -C $staging
        Remove-Item $archive

        $bundle = Join-Path $staging "deploy\bundle"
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
        }
        $size = (Get-ChildItem $staging -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
        Write-Host ("Uploading commit {0} ({1:N1} MB) to Railway service '{2}'..." -f $commit, $size, $Service)

        # --no-gitignore: the bundle sits where .gitignore keeps it out of the repo; the
        # folder holds only the commit's files and the bundle, so nothing else goes.
        railway up $staging --path-as-root --no-gitignore --ci --service $Service --message "commit $commit"
        if ($LASTEXITCODE -ne 0) { throw "railway up failed (exit $LASTEXITCODE)" }
        Write-Host "Deployed commit $commit."
    }
    finally {
        Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
    }
}
finally {
    Pop-Location
}
