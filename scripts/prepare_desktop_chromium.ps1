$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$ResolvedRoot = [IO.Path]::GetFullPath($Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
$Destination = [IO.Path]::GetFullPath((Join-Path $ResolvedRoot "build\chromium"))
$Marker = [IO.Path]::GetFullPath((Join-Path $ResolvedRoot "build\chromium-source.txt"))
if (-not $Destination.StartsWith($ResolvedRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
  throw "Chromium staging path escaped the project directory: $Destination"
}

if (-not (Test-Path -LiteralPath $Python)) {
  throw "Python environment is missing: $Python"
}

$MarkerParent = Split-Path -Parent $Marker
New-Item -ItemType Directory -Path $MarkerParent -Force | Out-Null
& $Python -c "from pathlib import Path; from playwright.sync_api import sync_playwright; import sys;`nwith sync_playwright() as p: Path(sys.argv[1]).write_text(p.chromium.executable_path, encoding='utf-8')" $Marker
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Marker)) {
  throw "Unable to resolve Playwright Chromium. Run: .\.venv\Scripts\python.exe -m playwright install chromium"
}
$Executable = (Get-Content -LiteralPath $Marker -Raw -Encoding UTF8).Trim()
if (-not (Test-Path -LiteralPath $Executable)) {
  & $Python -m playwright install chromium
  if ($LASTEXITCODE -ne 0) { throw "Playwright Chromium installation failed: $LASTEXITCODE" }
  & $Python -c "from pathlib import Path; from playwright.sync_api import sync_playwright; import sys;`nwith sync_playwright() as p: Path(sys.argv[1]).write_text(p.chromium.executable_path, encoding='utf-8')" $Marker
  if ($LASTEXITCODE -ne 0) { throw "Unable to resolve installed Playwright Chromium" }
  $Executable = (Get-Content -LiteralPath $Marker -Raw -Encoding UTF8).Trim()
}

$ChromeRoot = Split-Path -Parent $Executable
if ((Split-Path -Leaf $Executable) -ne "chrome.exe") {
  throw "Unexpected Chromium executable: $Executable"
}

if (Test-Path -LiteralPath $Destination) {
  Remove-Item -LiteralPath $Destination -Recurse -Force
}
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
Copy-Item -LiteralPath $ChromeRoot -Destination (Join-Path $Destination "chrome-win64") -Recurse -Force

$BundledChrome = Join-Path $Destination "chrome-win64\chrome.exe"
if (-not (Test-Path -LiteralPath $BundledChrome)) {
  throw "Bundled Chromium was not staged: $BundledChrome"
}
Write-Host "Bundled Chromium staged: $BundledChrome"
