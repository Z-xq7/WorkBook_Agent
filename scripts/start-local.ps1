[CmdletBinding()]
param(
    [switch]$UseTestDatabase,
    [switch]$UseFakeEmbedding,
    [switch]$UseFakeLlm,
    [switch]$Migrate,
    [switch]$Wait,
    [ValidateRange(1024, 65535)]
    [int]$BackendPort = 8000,
    [ValidateRange(1024, 65535)]
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$localRoot = Join-Path $projectRoot ".local"
$envFile = Join-Path $localRoot "env.local"
$runRoot = Join-Path $localRoot "run"
$stateFile = Join-Path $runRoot "processes.json"
$logRoot = Join-Path $localRoot "logs"
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$backendRoot = Join-Path $projectRoot "backend"
$frontendRoot = Join-Path $projectRoot "frontend"
$viteScript = Join-Path $frontendRoot "node_modules\vite\bin\vite.js"

function Read-EnvironmentFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Local environment file not found: $Path. Run scripts/bootstrap-local.ps1 first."
    }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        if ($line -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
            $values[$Matches[1]] = $Matches[2]
        }
    }
    return $values
}

function Test-RecordedProcess($Record) {
    try {
        $process = Get-Process -Id $Record.pid -ErrorAction Stop
        return $process.StartTime.ToUniversalTime().Ticks -eq [long]$Record.start_time_ticks
    }
    catch {
        return $false
    }
}

function Stop-RecordedProcess($Record) {
    if (Test-RecordedProcess $Record) {
        Stop-Process -Id $Record.pid -Force -ErrorAction SilentlyContinue
    }
}

function Test-PortInUse([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $connection = $client.ConnectAsync("127.0.0.1", $Port)
        if ($connection.Wait(250)) {
            return $client.Connected
        }
        return $false
    }
    catch {
        return $false
    }
    finally {
        $client.Dispose()
    }
}

function Wait-HttpEndpoint([string]$Url, [int]$Seconds = 45) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                return
            }
        }
        catch {
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out waiting for $Url"
}

function Wait-ProcessAlive($Process, [string]$Name) {
    Start-Sleep -Milliseconds 800
    $Process.Refresh()
    if ($Process.HasExited) {
        throw "$Name exited during startup. Check the logs under .local/logs/."
    }
}

New-Item -ItemType Directory -Force -Path $runRoot | Out-Null
New-Item -ItemType Directory -Force -Path $logRoot | Out-Null

if (Test-Path -LiteralPath $stateFile) {
    $previous = Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $alive = @($previous.processes | Where-Object { Test-RecordedProcess $_ })
    if ($alive.Count -gt 0) {
        throw "Local services are already running. Run scripts/stop-local.ps1 before starting again."
    }
    Remove-Item -LiteralPath $stateFile -Force
}

foreach ($port in @($BackendPort, $FrontendPort)) {
    if (Test-PortInUse $port) {
        throw "Port $port is already in use by a process not started by these scripts."
    }
}

if (-not (Test-Path -LiteralPath $python)) {
    throw "Python environment not found: $python"
}
$node = (Get-Command node.exe -ErrorAction Stop).Source
if (-not (Test-Path -LiteralPath $viteScript)) {
    throw "Frontend dependencies are missing. Run npm install in frontend first."
}

$environment = Read-EnvironmentFile $envFile
foreach ($entry in $environment.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
}
if ($UseTestDatabase) {
    $testUrl = $environment["TEST_DATABASE_URL"]
    if (-not $testUrl) {
        throw "TEST_DATABASE_URL is missing from $envFile"
    }
    [Environment]::SetEnvironmentVariable("DATABASE_URL", $testUrl, "Process")
}
if ($UseFakeEmbedding) {
    [Environment]::SetEnvironmentVariable(
        "EMBEDDING_PROVIDER",
        "deterministic_fake",
        "Process"
    )
}
if ($UseFakeLlm) {
    [Environment]::SetEnvironmentVariable(
        "LLM_PROVIDER",
        "deterministic_fake",
        "Process"
    )
}
if ($Migrate) {
    Push-Location $backendRoot
    try {
        & $python -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) {
            throw "Database migration failed."
        }
    }
    finally {
        Pop-Location
    }
}

$started = New-Object System.Collections.ArrayList
try {
    $backendOut = Join-Path $logRoot "backend.stdout.log"
    $backendErr = Join-Path $logRoot "backend.stderr.log"
    $backendProcess = Start-Process -FilePath $python `
        -ArgumentList @("-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", $BackendPort) `
        -WorkingDirectory $backendRoot `
        -RedirectStandardOutput $backendOut `
        -RedirectStandardError $backendErr `
        -WindowStyle Hidden `
        -PassThru
    $backendRecord = [pscustomobject]@{
        name = "backend"
        pid = $backendProcess.Id
        start_time_ticks = $backendProcess.StartTime.ToUniversalTime().Ticks
        command = "uvicorn main:app 127.0.0.1:$BackendPort"
    }
    [void]$started.Add($backendRecord)
    Wait-HttpEndpoint "http://127.0.0.1:$BackendPort/readyz"

    $workerOut = Join-Path $logRoot "worker.stdout.log"
    $workerErr = Join-Path $logRoot "worker.stderr.log"
    $workerProcess = Start-Process -FilePath $python `
        -ArgumentList @("-m", "app.worker") `
        -WorkingDirectory $backendRoot `
        -RedirectStandardOutput $workerOut `
        -RedirectStandardError $workerErr `
        -WindowStyle Hidden `
        -PassThru
    Wait-ProcessAlive $workerProcess "Worker"
    $workerRecord = [pscustomobject]@{
        name = "worker"
        pid = $workerProcess.Id
        start_time_ticks = $workerProcess.StartTime.ToUniversalTime().Ticks
        command = "python -m app.worker"
    }
    [void]$started.Add($workerRecord)

    [Environment]::SetEnvironmentVariable(
        "VITE_API_TARGET",
        "http://127.0.0.1:$BackendPort",
        "Process"
    )
    $frontendOut = Join-Path $logRoot "frontend.stdout.log"
    $frontendErr = Join-Path $logRoot "frontend.stderr.log"
    $frontendProcess = Start-Process -FilePath $node `
        -ArgumentList @($viteScript, "--host", "127.0.0.1", "--port", $FrontendPort, "--strictPort") `
        -WorkingDirectory $frontendRoot `
        -RedirectStandardOutput $frontendOut `
        -RedirectStandardError $frontendErr `
        -WindowStyle Hidden `
        -PassThru
    $frontendRecord = [pscustomobject]@{
        name = "frontend"
        pid = $frontendProcess.Id
        start_time_ticks = $frontendProcess.StartTime.ToUniversalTime().Ticks
        command = "vite 127.0.0.1:$FrontendPort"
    }
    [void]$started.Add($frontendRecord)
    Wait-HttpEndpoint "http://127.0.0.1:$FrontendPort/"

    @{ processes = @($started) } | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath $stateFile -Encoding UTF8
    Write-Host "Backend:  http://127.0.0.1:$BackendPort"
    Write-Host "Worker:   polling document, generation and export tasks"
    Write-Host "Frontend: http://127.0.0.1:$FrontendPort"
    Write-Host "Logs and process IDs are stored under .local/."
}
catch {
    foreach ($record in $started) {
        Stop-RecordedProcess $record
    }
    if (Test-Path -LiteralPath $stateFile) {
        Remove-Item -LiteralPath $stateFile -Force
    }
    throw
}

if ($Wait) {
    try {
        while ($true) {
            foreach ($record in $started) {
                if (-not (Test-RecordedProcess $record)) {
                    throw "Local service '$($record.name)' exited unexpectedly. Check the logs under .local/logs/."
                }
            }
            Start-Sleep -Seconds 2
        }
    }
    finally {
        foreach ($record in $started) {
            Stop-RecordedProcess $record
        }
        if (Test-Path -LiteralPath $stateFile) {
            Remove-Item -LiteralPath $stateFile -Force
        }
    }
}
