# Builds with the C# compiler that ships with Windows; nothing to install.
param([switch]$Test)
$ErrorActionPreference = 'Stop'
$fw  = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$wmd = "$env:WINDIR\System32\WinMetadata"
$out = Join-Path $PSScriptRoot 'bin'
New-Item -ItemType Directory -Force $out | Out-Null
$refs = @("$wmd\Windows.Foundation.winmd","$wmd\Windows.Media.winmd","$wmd\Windows.Storage.winmd",
  "$fw\System.Runtime.dll","$fw\System.Runtime.InteropServices.WindowsRuntime.dll","$fw\System.Threading.Tasks.dll",
  "$fw\System.dll","$fw\System.Core.dll","$fw\System.Drawing.dll","$fw\System.Windows.Forms.dll") | % { "/r:$_" }
$common = @('/nologo','/unsafe','/optimize+','/platform:x64') + $refs
$src = Get-ChildItem "$PSScriptRoot\src\*.cs" | % FullName
if ($Test) {
  $extra = @(Get-ChildItem "$PSScriptRoot\tests\*.cs" | % FullName)
  & "$fw\csc.exe" @common /target:exe "/out:$out\Tests.exe" /main:RollerSeek.Tests @src @extra
} else {
  & "$fw\csc.exe" @common /target:winexe "/out:$out\RollerSeek.exe" /main:RollerSeek.Program "/win32manifest:$PSScriptRoot\src\app.manifest" @src
  Copy-Item "$PSScriptRoot\src\app.config" "$out\RollerSeek.exe.config" -Force
}
if ($LASTEXITCODE) { throw "build failed" }
