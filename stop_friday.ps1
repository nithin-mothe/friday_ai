param(
    [switch]$Quiet
)

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRootLower = $projectRoot.ToLowerInvariant()
$stopped = 0
$pidFile = Join-Path $projectRoot "data\friday.pid"

if (Test-Path $pidFile) {
    $pidText = (Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $fridayPid = 0
    if ([int]::TryParse($pidText, [ref]$fridayPid)) {
        $pidProcess = Get-Process -Id $fridayPid -ErrorAction SilentlyContinue
        if ($pidProcess -and $pidProcess.ProcessName -in @("python", "pythonw")) {
            Stop-Process -Id $fridayPid -Force
            $stopped += 1
        }
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
}

$allProcesses = Get-CimInstance Win32_Process
$processById = @{}
foreach ($item in $allProcesses) {
    $processById[[int]$item.ProcessId] = $item
}

$processes = $allProcesses |
    Where-Object {
        if ($_.Name -notin @("python.exe", "pythonw.exe")) {
            return $false
        }
        if (-not $_.CommandLine -or -not $_.CommandLine.ToLowerInvariant().Contains("main.py")) {
            return $false
        }

        $commandLine = $_.CommandLine.ToLowerInvariant()
        if ($commandLine.Contains($projectRootLower)) {
            return $true
        }

        $parent = $processById[[int]$_.ParentProcessId]
        if ($parent -and $parent.CommandLine) {
            return $parent.CommandLine.ToLowerInvariant().Contains($projectRootLower)
        }

        return $false
    }

foreach ($process in $processes) {
    if (Get-Process -Id $process.ProcessId -ErrorAction SilentlyContinue) {
        Stop-Process -Id $process.ProcessId -Force
        $stopped += 1
    }
}

if (-not $Quiet) {
    if ($stopped -gt 0) {
        Write-Host "Stopped $stopped FRIDAY process(es)." -ForegroundColor Green
    } else {
        Write-Host "No FRIDAY process was running." -ForegroundColor Yellow
    }
}
