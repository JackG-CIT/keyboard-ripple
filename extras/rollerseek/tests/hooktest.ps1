# Sends real key events through Windows while RollerSeek runs, checking system volume and Spotify.
# Injects input: never run it with a game open. Restores volume and Spotify position.
$ErrorActionPreference='Stop'
if (Get-Process | ? { $_.Name -match '^VALORANT' }) { throw 'Close VALORANT first.' }
if (-not (Get-Process RollerSeek -EA SilentlyContinue)) { throw 'Start RollerSeek first.' }
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class K {
 [StructLayout(LayoutKind.Sequential)] struct KI { public ushort vk, sc; public uint fl, t; public IntPtr x; }
 [StructLayout(LayoutKind.Sequential)] struct IN { public uint type; public KI ki; public int p1, p2; }
 [DllImport("user32.dll")] static extern uint SendInput(uint n, IN[] i, int s);
 [DllImport("user32.dll")] static extern short GetAsyncKeyState(int vk);
 public static void Key(int vk, bool up) { var i=new IN{type=1}; i.ki.vk=(ushort)vk; i.ki.fl=(uint)((up?2:0)|((vk==0xA3||vk==0xAE||vk==0xAF)?1:0)); SendInput(1,new[]{i},Marshal.SizeOf(typeof(IN))); }
 public static void Tap(int vk){ Key(vk,false); Key(vk,true); }
 public static bool Down(int vk){ return (GetAsyncKeyState(vk)&0x8000)!=0; }
}
[ComImport,Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MME{}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IMME{ int n0(); int GetDefaultAudioEndpoint(int f,int r,out IMMD d); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IMMD{ int Activate(ref Guid g,int c,IntPtr p,[MarshalAs(UnmanagedType.IUnknown)] out object o); }
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAEV{ int a();int b();int c();int d(); int SetScalar(float v,ref Guid g); int e(); int GetScalar(out float v); }
public static class Vol { static IAEV V(){ IMMD d; ((IMME)new MME()).GetDefaultAudioEndpoint(0,1,out d); var g=typeof(IAEV).GUID; object o; d.Activate(ref g,23,IntPtr.Zero,out o); return (IAEV)o; }
 public static int Get(){ float f; V().GetScalar(out f); return (int)Math.Round(f*100);} public static void Set(int p){ var g=Guid.Empty; V().SetScalar(p/100f,ref g);} }
'@
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Await($op,$t){ $k=$m.MakeGenericMethod($t).Invoke($null,@($op)); $null=$k.Wait(5000); $k.Result }
$mgr=Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$sp=$mgr.GetSessions()|?{$_.SourceAppUserModelId -match '^Spotify'}|select -First 1
if(-not $sp){throw 'Spotify is not running.'}
if("$($sp.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing'){throw 'Pause Spotify first.'}
function Pos{ $sp.GetTimelineProperties().Position.TotalSeconds }
function SeekTo($s){ $null=Await ($sp.TryChangePlaybackPositionAsync([long]($s*1e7))) ([bool]); Start-Sleep -Milliseconds 2000 }
function Check($n,$ok,$d){ if($ok){"PASS  $n  $d"}else{"FAIL  $n  $d"; $script:bad++} }
function SpVol($set){ $a=@('--volume'); if($set -ne $null){$a+=$set}; [int](& "$PSScriptRoot\..\bin\Tests.exe" @a | select -First 1) }
$bad=0; $LS=0xA0; $s0=SpVol; $LC=0xA2;$RC=0xA3;$U=0xAF;$D=0xAE
$v0=[Vol]::Get(); $p0=Pos; $mid=[math]::Floor($sp.GetTimelineProperties().EndTime.TotalSeconds/2)
function Run($mod,$vk,$n){ $a=[Vol]::Get();$b=Pos; $c=SpVol; if($mod){[K]::Key($mod,$false)}; 1..$n|%{[K]::Tap($vk)}; if($mod){[K]::Key($mod,$true)}; Start-Sleep -Milliseconds 1800; $script:ds=(SpVol)-$c; $script:dv=[Vol]::Get()-$a; $script:dp=[math]::Round((Pos)-$b,3) }
try {
  [Vol]::Set(40); SeekTo $mid
  Run 0 $U 3;   Check 'roller up alone: volume up, no seek'   ($dv -gt 0 -and $dp -eq 0) "dVol=$dv dPos=$dp"
  Run 0 $D 3;   Check 'roller down alone: volume down, no seek' ($dv -lt 0 -and $dp -eq 0) "dVol=$dv dPos=$dp"
  Run $LC $U 1; Check 'LCtrl + up: +5 s, volume unchanged'    ($dv -eq 0 -and $dp -eq 5) "dVol=$dv dPos=$dp"
  Run $LC $D 1; Check 'LCtrl + down: -5 s, volume unchanged'  ($dv -eq 0 -and $dp -eq -5) "dVol=$dv dPos=$dp"
  Run $LC $U 10;Check 'LCtrl + 10 rapid up: +50 s'            ($dv -eq 0 -and $dp -eq 50) "dVol=$dv dPos=$dp"
  Run $LC $D 10;Check 'LCtrl + 10 rapid down: -50 s'          ($dv -eq 0 -and $dp -eq -50) "dVol=$dv dPos=$dp"
  $null=SpVol 50
  Run $LS $U 1; Check 'LShift + up: Spotify +2%, system and position unchanged'   ($ds -eq 2 -and $dv -eq 0 -and $dp -eq 0) "dSpotify=$ds dVol=$dv dPos=$dp"
  Run $LS $D 10;Check 'LShift + 10 rapid down: Spotify -20%' ($ds -eq -20 -and $dv -eq 0 -and $dp -eq 0) "dSpotify=$ds dVol=$dv dPos=$dp"
  Run $LS $D 30;Check 'LShift + 30 down: stops at 0'          ((SpVol) -eq 0 -and $dv -eq 0) "Spotify=$(SpVol)"
  Run $LS $U 70;Check 'LShift + 70 up: stops at 100'          ((SpVol) -eq 100 -and $dv -eq 0) "Spotify=$(SpVol)"
  Run $LC $U 1; Check 'LCtrl seek leaves Spotify volume alone' ($ds -eq 0 -and $dp -eq 5) "dSpotify=$ds dPos=$dp"
  Run $RC $U 2; Check 'RCtrl + up: volume up, no seek'        ($dv -gt 0 -and $dp -eq 0) "dVol=$dv dPos=$dp"
  [K]::Key($LC,$false); Start-Sleep -Milliseconds 60; $h=[K]::Down($LC); [K]::Key(0x87,$false); Start-Sleep -Milliseconds 30; $f=[K]::Down(0x87); [K]::Key(0x87,$true); [K]::Key($LC,$true); Start-Sleep -Milliseconds 60
  Check 'LCtrl and another key (F24) still reach Windows' ($h -and $f -and -not [K]::Down($LC)) "ctrl=$h f24=$f released=$(-not [K]::Down($LC))"
  & "$env:LOCALAPPDATA\Programs\RollerSeek\RollerSeek.exe" --exit; Get-Process RollerSeek -EA SilentlyContinue | Wait-Process -Timeout 5
  Run $LC $U 2; Check 'control: after exit, LCtrl + up is volume again' ($dv -gt 0 -and $dp -eq 0) "dVol=$dv dPos=$dp"
} finally { [K]::Key($LC,$true); [K]::Key($RC,$true); [K]::Key($LS,$true); [Vol]::Set($v0); $null=SpVol $s0; SeekTo $p0; Start-Process "$env:LOCALAPPDATA\Programs\RollerSeek\RollerSeek.exe" }
"restored: Spotify volume $(SpVol) (was $s0), volume $([Vol]::Get()) (was $v0), position $(Pos) (was $p0); failures: $bad"

