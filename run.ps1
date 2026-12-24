#Requires -Version 5
# Launches the analyzer, creating the virtual environment on first run.
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Creating virtual environment..."
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { py -3 -m venv .venv } else { python -m venv .venv }
    & $python -m pip install --upgrade pip
    & $python -m pip install -e .
}
& $python -m aoe2ra @args
