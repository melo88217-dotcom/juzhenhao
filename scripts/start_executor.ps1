$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $env:EXECUTOR_ID -or -not $env:EXECUTOR_TOKEN) {
  throw "请先设置 EXECUTOR_ID 与 EXECUTOR_TOKEN"
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  throw "未找到 .venv，请先运行 scripts\start_dev.ps1"
}

.\.venv\Scripts\python.exe -m pip install -r executor\requirements.txt
$env:PYTHONPATH = "$Root\executor"
.\.venv\Scripts\python.exe -m agent.main

