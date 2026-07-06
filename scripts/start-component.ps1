param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("frontend", "backend")]
    [string]$Component
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Import-EnvFile {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) {
            continue
        }

        $separator = $trimmed.IndexOf("=")
        $name = $trimmed.Substring(0, $separator).Trim()
        $value = $trimmed.Substring($separator + 1).Trim()
        if (($value.StartsWith('"') -and $value.EndsWith('"')) -or
            ($value.StartsWith("'") -and $value.EndsWith("'"))) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        [Environment]::SetEnvironmentVariable($name, $value, "Process")
    }
}

function Get-RequiredPort {
    param([string]$Name)

    $rawValue = [Environment]::GetEnvironmentVariable($Name, "Process")
    $port = 0
    if (-not [int]::TryParse($rawValue, [ref]$port) -or $port -lt 1 -or $port -gt 65535) {
        throw "$Name is missing or invalid in .env.development"
    }
    return $port
}

function Assert-PortAvailable {
    param([int]$Port)

    $existingListener = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    if ($existingListener) {
        throw "Port $Port is already in use. Stop the existing project process before starting another instance."
    }

    $listener = [System.Net.Sockets.TcpListener]::new(
        [System.Net.IPAddress]::Loopback,
        $Port
    )
    try {
        $listener.Start()
    }
    catch {
        throw "Port $Port is already in use. Stop the existing project process before starting another instance."
    }
    finally {
        $listener.Stop()
    }
}

Set-Location -LiteralPath $Root
Import-EnvFile (Join-Path $Root ".env")
Import-EnvFile (Join-Path $Root ".env.development")

if ($Component -eq "frontend") {
    $port = Get-RequiredPort "FRONTEND_PORT"
    Assert-PortAvailable $port

    if (-not (Test-Path -LiteralPath (Join-Path $Root "frontend\node_modules"))) {
        throw "frontend/node_modules is missing. Run npm install in the frontend directory first."
    }

    Write-Host "Starting frontend: http://localhost:$port"
    Set-Location -LiteralPath (Join-Path $Root "frontend")
    & npm run dev
    exit $LASTEXITCODE
}

$port = Get-RequiredPort "BACKEND_PORT"
Assert-PortAvailable $port

$python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw ".venv/Scripts/python.exe is missing. Install the backend environment first."
}

$hostAddress = [Environment]::GetEnvironmentVariable("BACKEND_HOST", "Process")
if ([string]::IsNullOrWhiteSpace($hostAddress)) {
    throw "BACKEND_HOST is missing in .env.development"
}

Write-Host "Starting backend API: http://localhost:$port"
& $python -m uvicorn app.main:app --app-dir backend --host $hostAddress --port $port --reload
exit $LASTEXITCODE
