param(
  [Parameter(Mandatory = $true)]
  [string]$ExecutablePath
)

$ErrorActionPreference = "Stop"
$Resolved = (Resolve-Path -LiteralPath $ExecutablePath).Path
if (-not $Resolved.EndsWith(".exe", [System.StringComparison]::OrdinalIgnoreCase)) {
  throw "ExecutablePath 必须指向执行终端 exe"
}
$Startup = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $Startup "ZhiyamediaExecutor.lnk"
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Resolved
$Shortcut.WorkingDirectory = Split-Path -Parent $Resolved
$Shortcut.Save()
Write-Host "已添加当前 Windows 用户开机自启：$ShortcutPath"
