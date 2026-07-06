$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install -r executor\requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Executor build dependency installation failed: $LASTEXITCODE" }
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean executor\zhiyamedia-executor.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed: $LASTEXITCODE" }

$Output = Join-Path $Root "dist\ZhiyamediaExecutor.exe"
if (-not (Test-Path -LiteralPath $Output)) { throw "Expected executor binary was not generated: $Output" }

Write-Host "Executor binary generated: $Output"
