$ErrorActionPreference = "Stop"

$startupFile = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\FRIDAY_START.bat"

if (Test-Path -LiteralPath $startupFile) {
    Remove-Item -LiteralPath $startupFile -Force
    Write-Host "FRIDAY startup launch disabled."
} else {
    Write-Host "FRIDAY startup launch was already disabled."
}
