$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r executor\requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Desktop Python dependency installation failed: $LASTEXITCODE" }

.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean backend\zhiyamedia-backend.spec
if ($LASTEXITCODE -ne 0) { throw "Desktop backend build failed: $LASTEXITCODE" }

.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean executor\zhiyamedia-executor-runtime.spec
if ($LASTEXITCODE -ne 0) { throw "Desktop executor build failed: $LASTEXITCODE" }

$Backend = Join-Path $Root "dist\ZhiyamediaBackend.exe"
$Executor = Join-Path $Root "dist\ZhiyamediaExecutorRuntime.exe"
foreach ($Executable in @($Backend, $Executor)) {
  if (-not (Test-Path -LiteralPath $Executable)) {
    throw "Expected desktop executable was not generated: $Executable"
  }
}

Write-Host "Desktop Python executables generated."
