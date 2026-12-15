[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 55432,
    [string]$PostgresBin = $env:PG_BIN
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$localRoot = Join-Path $projectRoot ".local"
$dataRoot = Join-Path $localRoot "postgres\data"
$logFile = Join-Path $localRoot "postgres\postgres.log"
$secretsFile = Join-Path $localRoot "database-secrets.json"
$envFile = Join-Path $localRoot "env.local"

function New-RandomSecret([int]$ByteCount = 32) {
    $bytes = [byte[]]::new($ByteCount)
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    return [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

function Find-PostgresBin {
    if ($PostgresBin) {
        return $PostgresBin
    }
    $service = Get-CimInstance Win32_Service |
        Where-Object { $_.Name -like "postgresql*" -and $_.PathName -match '^"(.+)\\bin\\' } |
        Select-Object -First 1
    if ($service -and $service.PathName -match '^"(.+)\\bin\\') {
        return (Join-Path $Matches[1] "bin")
    }
    throw "PostgreSQL binaries were not found. Set PG_BIN to the directory containing initdb and pg_ctl."
}

function Invoke-Psql([string]$Password, [string]$Sql) {
    $previous = $env:PGPASSWORD
    try {
        $env:PGPASSWORD = $Password
        $Sql | & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $Port -U postgres -d postgres
        if ($LASTEXITCODE -ne 0) {
            throw "PostgreSQL command failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        $env:PGPASSWORD = $previous
    }
}

function Read-DatabaseScalar([string]$Password, [string]$Sql) {
    $previous = $env:PGPASSWORD
    try {
        $env:PGPASSWORD = $Password
        $result = & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $Port -U postgres -d postgres -tAc $Sql
        if ($LASTEXITCODE -ne 0) {
            throw "PostgreSQL query failed with exit code $LASTEXITCODE"
        }
        return ($result | Out-String).Trim()
    }
    finally {
        $env:PGPASSWORD = $previous
    }
}

$bin = Find-PostgresBin
$initdb = Join-Path $bin "initdb.exe"
$pgCtl = Join-Path $bin "pg_ctl.exe"
$psql = Join-Path $bin "psql.exe"
foreach ($binary in @($initdb, $pgCtl, $psql)) {
    if (-not (Test-Path -LiteralPath $binary)) {
        throw "Required PostgreSQL binary not found: $binary"
    }
}

New-Item -ItemType Directory -Force -Path $localRoot | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $localRoot "postgres") | Out-Null

if (-not (Test-Path -LiteralPath $dataRoot)) {
    $initialSecrets = [ordered]@{
        admin = New-RandomSecret
        dev = New-RandomSecret
        test = New-RandomSecret
    }
    $adminPasswordFile = Join-Path $localRoot "postgres-admin.pw"
    [System.IO.File]::WriteAllText($adminPasswordFile, $initialSecrets.admin, [System.Text.Encoding]::ASCII)
    & $initdb -D $dataRoot -U postgres "--pwfile=$adminPasswordFile" `
        --auth-host=scram-sha-256 --auth-local=scram-sha-256 --encoding=UTF8 --no-locale
    if ($LASTEXITCODE -ne 0) {
        throw "initdb failed with exit code $LASTEXITCODE"
    }
    Remove-Item -LiteralPath $adminPasswordFile
    $initialSecrets | ConvertTo-Json | Set-Content -LiteralPath $secretsFile -Encoding UTF8NoBOM
}

if (-not (Test-Path -LiteralPath $secretsFile)) {
    throw "Existing database found without $secretsFile. Refusing to reset or guess credentials."
}
$secrets = Get-Content -LiteralPath $secretsFile -Raw -Encoding UTF8 | ConvertFrom-Json

& $pgCtl -D $dataRoot status *> $null
if ($LASTEXITCODE -ne 0) {
    & $pgCtl -D $dataRoot -l $logFile -o "-p $Port -h 127.0.0.1" -w start
    if ($LASTEXITCODE -ne 0) {
        throw "Could not start the project-local PostgreSQL cluster"
    }
}

$roleSpecs = @(
    @{ Name = "workbook_agent_dev"; Database = "workbook_agent_dev"; Password = $secrets.dev },
    @{ Name = "workbook_agent_test"; Database = "workbook_agent_test"; Password = $secrets.test }
)
foreach ($spec in $roleSpecs) {
    $roleExists = Read-DatabaseScalar $secrets.admin "SELECT 1 FROM pg_roles WHERE rolname = '$($spec.Name)'"
    if ($roleExists -eq "1") {
        Invoke-Psql $secrets.admin "ALTER ROLE $($spec.Name) WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '$($spec.Password)';"
    }
    else {
        Invoke-Psql $secrets.admin "CREATE ROLE $($spec.Name) WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '$($spec.Password)';"
    }
    $databaseExists = Read-DatabaseScalar $secrets.admin "SELECT 1 FROM pg_database WHERE datname = '$($spec.Database)'"
    if ($databaseExists -ne "1") {
        $env:PGPASSWORD = $secrets.admin
        try {
            & (Join-Path $bin "createdb.exe") -h 127.0.0.1 -p $Port -U postgres -O $spec.Name $spec.Database
            if ($LASTEXITCODE -ne 0) {
                throw "Could not create database $($spec.Database)"
            }
        }
        finally {
            $env:PGPASSWORD = $null
        }
    }
    Invoke-Psql $secrets.admin @"
REVOKE ALL ON DATABASE $($spec.Database) FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE $($spec.Database) TO $($spec.Name);
"@
}

$environment = [ordered]@{}
if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
        if ($line -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
            $environment[$Matches[1]] = $Matches[2]
        }
    }
}
$environment["APP_ENV"] = "development"
$environment["DATABASE_URL"] = "postgresql+asyncpg://workbook_agent_dev:$($secrets.dev)@127.0.0.1:$Port/workbook_agent_dev"
$environment["TEST_DATABASE_URL"] = "postgresql+asyncpg://workbook_agent_test:$($secrets.test)@127.0.0.1:$Port/workbook_agent_test"
$environment["JWT_SECRET"] = if ($environment.Contains("JWT_SECRET")) { $environment["JWT_SECRET"] } else { New-RandomSecret }
$environment["REFRESH_HMAC_SECRET"] = if ($environment.Contains("REFRESH_HMAC_SECRET")) { $environment["REFRESH_HMAC_SECRET"] } else { New-RandomSecret }
$environment["ACCESS_TOKEN_TTL_MINUTES"] = "30"
$environment["REFRESH_TOKEN_TTL_DAYS"] = "7"
$environment["COOKIE_SECURE"] = "false"
$environment["TRUSTED_HOSTS"] = "localhost,127.0.0.1,testserver"
$environment.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" } |
    Set-Content -LiteralPath $envFile -Encoding UTF8NoBOM

Write-Host "Project-local PostgreSQL is ready at 127.0.0.1:$Port."
Write-Host "Development and test databases use separate least-privilege roles."
Write-Host "Local connection values were written only to ignored files under .local/."

