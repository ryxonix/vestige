#requires -Version 5.1
<#
.SYNOPSIS
  Install Vestige from GitHub and prepare its browser runtime.

.DESCRIPTION
  Uses pipx so Vestige lives in its own environment and its `vestige` command is
  available from any shell. Git is used when available; otherwise the installer
  downloads GitHub's source archive. The managed Playwright Chromium runtime is
  installed unless -SkipBrowser is supplied. A detected Chrome, Edge or Brave
  install is also usable.

.PARAMETER Ref
  Branch, tag or commit to install. Defaults to main.

.PARAMETER SkipBrowser
  Do not download the managed Chromium runtime.

.PARAMETER NoPathUpdate
  Do not call `pipx ensurepath`.

.EXAMPLE
  irm https://raw.githubusercontent.com/ryxonix/vestige/main/install.ps1 | iex

.EXAMPLE
  .\install.ps1 -Ref v0.2.0
#>
[CmdletBinding()]
param(
  [string]$Ref = "main",
  [switch]$SkipBrowser,
  [switch]$NoPathUpdate
)

$ErrorActionPreference = "Stop"
$Repo = "https://github.com/ryxonix/vestige"

function Write-Step([string]$Message) {
  Write-Host ""
  Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Note([string]$Message) {
  Write-Host "    $Message" -ForegroundColor DarkGray
}

Write-Host "Vestige installer" -ForegroundColor White
Write-Host "Local evidence workbench for browser extensions" -ForegroundColor DarkGray

Write-Step "Finding Python"
$python = $null
foreach ($candidate in @("python", "py")) {
  $command = Get-Command $candidate -ErrorAction SilentlyContinue
  if ($command) {
    $version = & $candidate -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and [version]$version -ge [version]"3.11") {
      $python = $candidate
      break
    }
  }
}
if (-not $python) {
  throw "Python 3.11 or newer is required. Install it from https://www.python.org/downloads/ and rerun this script."
}
Write-Note "Using $python ($(& $python --version 2>&1))"

Write-Step "Finding pipx"
& $python -m pipx --version *> $null
if ($LASTEXITCODE -ne 0) {
  Write-Note "pipx is not installed; installing it for the current user."
  & $python -m pip install --user --upgrade pipx
  if ($LASTEXITCODE -ne 0) {
    throw "Could not install pipx. Run: $python -m pip install --user pipx"
  }
}
if (-not $NoPathUpdate) {
  & $python -m pipx ensurepath *> $null
}

Write-Step "Installing Vestige"
$hasGit = Get-Command git -ErrorAction SilentlyContinue
$archiveRoot = $null
if ($hasGit) {
  $source = "git+https://github.com/ryxonix/vestige@$Ref"
} else {
  Write-Note "Git is not installed; downloading the GitHub source archive instead."
  $archiveRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("vestige-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Path $archiveRoot | Out-Null
  $archive = Join-Path $archiveRoot "source.zip"
  try {
    Invoke-WebRequest -Uri "https://codeload.github.com/ryxonix/vestige/zip/$Ref" -OutFile $archive
    Expand-Archive -Path $archive -DestinationPath $archiveRoot -Force
    $sourceDir = Get-ChildItem $archiveRoot -Directory | Select-Object -First 1
    if (-not $sourceDir) {
      throw "The source archive did not contain a project directory."
    }
    $source = $sourceDir.FullName
  } catch {
    throw "Could not download the Vestige source archive: $($_.Exception.Message)"
  }
}
Write-Note $source
& $python -m pipx install --force $source
if ($LASTEXITCODE -ne 0) {
  throw "pipx could not install Vestige from $source"
}
if ($archiveRoot) {
  Remove-Item -Path $archiveRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Step "Locating the launcher"
$binDir = ""
try {
  $binDir = (& $python -m pipx environment --value PIPX_BIN_DIR 2>$null).Trim()
} catch {
  $binDir = ""
}
if (-not $binDir) {
  $binDir = Join-Path $env:USERPROFILE ".local\bin"
}
$exe = Join-Path $binDir "vestige.exe"
if (-not (Test-Path $exe)) {
  $exe = Join-Path $binDir "vestige.cmd"
}
if (-not (Test-Path $exe)) {
  throw "Vestige installed but its launcher was not found in $binDir. Open a new terminal and run: vestige setup"
}
$env:PATH = "$binDir;$env:PATH"

Write-Step "Checking the browser runtime"
if ($SkipBrowser) {
  & $exe setup
} else {
  & $exe setup --install-chromium
}
if ($LASTEXITCODE -ne 0) {
  Write-Host ""
  Write-Host "Vestige is installed, but no usable Chromium browser was found." -ForegroundColor Yellow
  Write-Host "Install Chrome, Edge or Brave, or rerun: vestige setup --install-chromium" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Vestige is installed." -ForegroundColor Green
Write-Host "Open a new terminal and run:" -ForegroundColor White
Write-Host "  vestige" -ForegroundColor Yellow
Write-Host ""
Write-Host "If the launcher is not on PATH yet, run:" -ForegroundColor DarkGray
Write-Host "  & `"$exe`"" -ForegroundColor DarkGray
Write-Host "Documentation: $Repo" -ForegroundColor DarkGray
