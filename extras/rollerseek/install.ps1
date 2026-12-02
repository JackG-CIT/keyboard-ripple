# Installs for the current user (no admin). Use -Uninstall to remove everything.
param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$dir = "$env:LOCALAPPDATA\Programs\RollerSeek"
$exe = "$dir\RollerSeek.exe"
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

if (Test-Path $exe) {
  & $exe --exit
  Get-Process RollerSeek -ErrorAction SilentlyContinue | Wait-Process -Timeout 5
}
if ($Uninstall) {
  Remove-ItemProperty $run RollerSeek -ErrorAction SilentlyContinue
  foreach ($p in $dir, "$env:APPDATA\RollerSeek", "$env:LOCALAPPDATA\RollerSeek-diag.log") {
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
  }
  'RollerSeek removed.'
  return
}
& "$PSScriptRoot\build.ps1"
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item "$PSScriptRoot\bin\RollerSeek.exe", "$PSScriptRoot\bin\RollerSeek.exe.config" $dir -Force
Set-ItemProperty $run RollerSeek "`"$exe`""
"Installed to $dir and set to start with Windows."
