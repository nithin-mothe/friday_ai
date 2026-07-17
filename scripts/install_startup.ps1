$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $projectRoot "START_FRIDAY.bat"
$startupDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$startupFile = Join-Path $startupDir "FRIDAY_START.bat"

if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Missing launcher: $launcher"
}

New-Item -ItemType Directory -Force -Path $startupDir | Out-Null
Set-Content -LiteralPath $startupFile -Encoding ASCII -Value @(
    "@echo off",
    "cd /d `"$projectRoot`"",
    "start `"`" `"$launcher`""
)

Write-Host "FRIDAY startup launch enabled: $startupFile"
