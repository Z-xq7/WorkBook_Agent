[CmdletBinding()]
param(
    [string]$DatabaseHost = "localhost",
    [ValidateRange(1024, 65535)]
    [int]$Port = 5432,
    [string]$AdminUser = "postgres",
    [string]$AdminPassword = $env:PGADMIN_PASSWORD,
    [string]$PostgresBin = $env:PG_BIN
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$localRoot = Join-Path $projectRoot ".local"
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
    throw "PostgreSQL binaries were not found. Set PG_BIN to the directory containing psql."
}

function Invoke-Psql([string]$Password, [string]$Sql) {
    $previous = $env:PGPASSWORD
    try {
        $env:PGPASSWORD = $Password
        $Sql | & $psql -X -v ON_ERROR_STOP=1 -h $DatabaseHost -p $Port -U $AdminUser -d postgres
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
        $result = & $psql -X -v ON_ERROR_STOP=1 -h $DatabaseHost -p $Port -U $AdminUser -d postgres -tAc $Sql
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
$psql = Join-Path $bin "psql.exe"
$createdb = Join-Path $bin "createdb.exe"
foreach ($binary in @($psql, $createdb)) {
    if (-not (Test-Path -LiteralPath $binary)) {
        throw "Required PostgreSQL binary not found: $binary"
    }
}

if (-not $AdminPassword) {
    $securePassword = Read-Host "Password for PostgreSQL user $AdminUser" -AsSecureString
    $credential = New-Object System.Management.Automation.PSCredential($AdminUser, $securePassword)
    $AdminPassword = $credential.GetNetworkCredential().Password
}

$serverVersion = Read-DatabaseScalar $AdminPassword "SHOW server_version"
if (-not $serverVersion) {
    throw "Could not connect to PostgreSQL at ${DatabaseHost}:$Port"
}

New-Item -ItemType Directory -Force -Path $localRoot | Out-Null
if (Test-Path -LiteralPath $secretsFile) {
    $storedSecrets = Get-Content -LiteralPath $secretsFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $secrets = [ordered]@{
        dev = $storedSecrets.dev
        test = $storedSecrets.test
    }
}
else {
    $secrets = [ordered]@{
        dev = New-RandomSecret
        test = New-RandomSecret
    }
}
if (-not $secrets.dev -or -not $secrets.test) {
    throw "Existing database secret file is incomplete. Refusing to replace application passwords."
}

$roleSpecs = @(
    @{ Name = "workbook_agent_dev"; Database = "workbook_agent_dev"; Password = $secrets.dev },
    @{ Name = "workbook_agent_test"; Database = "workbook_agent_test"; Password = $secrets.test }
)
foreach ($spec in $roleSpecs) {
    $roleExists = Read-DatabaseScalar $AdminPassword "SELECT 1 FROM pg_roles WHERE rolname = '$($spec.Name)'"
    if ($roleExists -eq "1") {
        Invoke-Psql $AdminPassword "ALTER ROLE $($spec.Name) WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '$($spec.Password)';"
    }
    else {
        Invoke-Psql $AdminPassword "CREATE ROLE $($spec.Name) WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '$($spec.Password)';"
    }

    $databaseExists = Read-DatabaseScalar $AdminPassword "SELECT 1 FROM pg_database WHERE datname = '$($spec.Database)'"
    if ($databaseExists -ne "1") {
        $previous = $env:PGPASSWORD
        try {
            $env:PGPASSWORD = $AdminPassword
            & $createdb -h $DatabaseHost -p $Port -U $AdminUser -O $spec.Name $spec.Database
            if ($LASTEXITCODE -ne 0) {
                throw "Could not create database $($spec.Database)"
            }
        }
        finally {
            $env:PGPASSWORD = $previous
        }
    }
    Invoke-Psql $AdminPassword @"
REVOKE ALL ON DATABASE $($spec.Database) FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE $($spec.Database) TO $($spec.Name);
"@
}

$secrets | ConvertTo-Json | Set-Content -LiteralPath $secretsFile -Encoding UTF8

$environment = [ordered]@{}
if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
        if ($line -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
            $environment[$Matches[1]] = $Matches[2]
        }
    }
}
$environment["APP_ENV"] = "development"
$environment["DATABASE_URL"] = "postgresql+asyncpg://workbook_agent_dev:$($secrets.dev)@${DatabaseHost}:$Port/workbook_agent_dev"
$environment["TEST_DATABASE_URL"] = "postgresql+asyncpg://workbook_agent_test:$($secrets.test)@${DatabaseHost}:$Port/workbook_agent_test"
$environment["JWT_SECRET"] = if ($environment.Contains("JWT_SECRET")) { $environment["JWT_SECRET"] } else { New-RandomSecret }
$environment["REFRESH_HMAC_SECRET"] = if ($environment.Contains("REFRESH_HMAC_SECRET")) { $environment["REFRESH_HMAC_SECRET"] } else { New-RandomSecret }
$environment["ACCESS_TOKEN_TTL_MINUTES"] = "30"
$environment["REFRESH_TOKEN_TTL_DAYS"] = "7"
$environment["COOKIE_SECURE"] = "false"
$environment["TRUSTED_HOSTS"] = "localhost,127.0.0.1,testserver"
$environment.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" } |
    Set-Content -LiteralPath $envFile -Encoding UTF8

Write-Host "Connected to PostgreSQL $serverVersion at ${DatabaseHost}:$Port."
Write-Host "Development database: workbook_agent_dev"
Write-Host "Test database:        workbook_agent_test"
Write-Host "Application credentials were written only to ignored files under .local/."
