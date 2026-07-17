$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$distDir = Join-Path $projectRoot "dist"
$buildDir = Join-Path $projectRoot "build"
$releaseDir = Join-Path $projectRoot "release"
$zipPath = Join-Path $releaseDir "FRIDAY-v1-windows.zip"

Set-Location $projectRoot

if (Test-Path $distDir) {
    Remove-Item $distDir -Recurse -Force
}

if (Test-Path $buildDir) {
    Remove-Item $buildDir -Recurse -Force
}

if (Test-Path $releaseDir) {
    Remove-Item $releaseDir -Recurse -Force
}

New-Item -ItemType Directory -Path $releaseDir | Out-Null

$excludedModules = @(
    "cv2",
    "librosa",
    "matplotlib",
    "numba",
    "pandas",
    "pytest",
    "scipy",
    "sklearn",
    "tensorflow",
    "torch",
    "torchaudio",
    "torchvision",
    "transformers"
)

$excludeArgs = @()
foreach ($module in $excludedModules) {
    $excludeArgs += "--exclude-module"
    $excludeArgs += $module
}

pyinstaller --noconfirm --clean --name FRIDAY --onefile @excludeArgs main.py

if (-not (Test-Path (Join-Path $distDir "FRIDAY.exe"))) {
    throw "Build failed: dist\\FRIDAY.exe was not created."
}

$bundleDir = Join-Path $releaseDir "FRIDAY-v1-windows"
New-Item -ItemType Directory -Path $bundleDir | Out-Null

Copy-Item (Join-Path $distDir "FRIDAY.exe") $bundleDir
Copy-Item (Join-Path $projectRoot ".env.example") $bundleDir
Copy-Item (Join-Path $projectRoot "README.md") $bundleDir

Compress-Archive -Path (Join-Path $bundleDir "*") -DestinationPath $zipPath -Force

Write-Host "Release bundle created:" $zipPath
