$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $PWD '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Host 'Creating virtual environment...'
    python -m venv .venv
    & $python -m pip install --quiet -e '.[dev]'
    & $python -m playwright install chromium
}
& $python -m vestige doctor
& $python -m vestige run --repeats 1
Write-Host ''
Write-Host 'Open the generated report from data/batches/<batch-id>/report/report.html'
