$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

Write-Host "Starting FRIDAY from: $projectRoot" -ForegroundColor Cyan
Write-Host "This window is FRIDAY's console. Close it with Ctrl+C, or say 'stop Friday'." -ForegroundColor Yellow
Write-Host ""

& "$projectRoot\stop_friday.ps1" -Quiet

$env:PYTHONPATH = $projectRoot
python .\main.py

Write-Host ""
Write-Host "FRIDAY has stopped. Press Enter to close this window." -ForegroundColor Yellow
Read-Host | Out-Null
