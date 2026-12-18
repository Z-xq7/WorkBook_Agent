$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$stateFile = Join-Path $projectRoot ".local\run\processes.json"

if (-not (Test-Path -LiteralPath $stateFile)) {
    Write-Host "No script-managed local services are recorded."
    exit 0
}

$state = Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
$stopped = 0
$stoppedNames = @()
foreach ($record in @($state.processes | Sort-Object name -Descending)) {
    try {
        $process = Get-Process -Id $record.pid -ErrorAction Stop
        if ($process.StartTime.ToUniversalTime().Ticks -eq [long]$record.start_time_ticks) {
            Stop-Process -Id $record.pid -Force -ErrorAction Stop
            $stopped += 1
            $stoppedNames += $record.name
        }
    }
    catch {
    }
}

Remove-Item -LiteralPath $stateFile -Force
if ($stopped -gt 0) {
    Write-Host "Stopped $stopped script-managed local process(es): $($stoppedNames -join ', ')."
}
else {
    Write-Host "No script-managed local process was still running."
}
