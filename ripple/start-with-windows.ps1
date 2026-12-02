# Makes Ripple start (hidden in the tray) when you sign in to Windows.
#   powershell -ExecutionPolicy Bypass -File start-with-windows.ps1           # turn on
#   powershell -ExecutionPolicy Bypass -File start-with-windows.ps1 -Remove   # turn off
param([switch]$Remove)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Ripple.lnk'
if ($Remove) {
  if (Test-Path $link) { Remove-Item $link; 'Ripple will no longer start with Windows.' } else { 'It was not set to start with Windows.' }
  return
}
$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pythonw) { throw 'pythonw was not found. Install Python from python.org and tick "Add python.exe to PATH".' }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = $pythonw
$s.Arguments = '"' + (Join-Path $PSScriptRoot 'ripple.pyw') + '" --minimized'
$s.WorkingDirectory = $PSScriptRoot
$s.Save()
"Ripple will start with Windows. Shortcut: $link"
