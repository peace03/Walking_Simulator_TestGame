# yunreal_player 프로세스의 오디오 세션 피크(0..1)를 sec 초 동안 100ms 간격으로 읽어 JSON 한 줄(max, mean, samples, found)로 출력.
param([double]$Sec = 3)
Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices; using System.Collections.Generic;
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDevEnum {}
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IMMDeviceEnumerator { int NotImpl1(); int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice d); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IMMDevice { int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAudioSessionManager2 { int n1(); int n2(); int GetSessionEnumerator(out IAudioSessionEnumerator e); }
[Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAudioSessionEnumerator { int GetCount(out int c); int GetSession(int i, out IAudioSessionControl s); }
[Guid("F4B1A599-7266-4319-A8CA-E70ACB11E8CD"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAudioSessionControl { int n0(); int n1(); int n2(); int n3(); int n4(); int n5(); int n6(); int n7(); int n8(); }
[Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAudioSessionControl2 { int n0(); int n1(); int n2(); int n3(); int n4(); int n5(); int n6(); int n7(); int n8(); int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string s); int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string s); int GetProcessId(out uint pid); }
[Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAudioMeterInformation { int GetPeakValue(out float p); }
public static class Meter {
  public static string Run(int pid, double sec) {
    var en = (IMMDeviceEnumerator)new MMDevEnum(); IMMDevice dev; en.GetDefaultAudioEndpoint(0, 1, out dev);
    Guid iid = new Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"); object o; dev.Activate(ref iid, 23, IntPtr.Zero, out o);
    var mgr = (IAudioSessionManager2)o; IAudioSessionEnumerator se; mgr.GetSessionEnumerator(out se);
    int n; se.GetCount(out n); var meters = new List<IAudioMeterInformation>();
    for (int i = 0; i < n; i++) { IAudioSessionControl c; se.GetSession(i, out c); var c2 = (IAudioSessionControl2)c; uint p; c2.GetProcessId(out p); if (p == (uint)pid) meters.Add((IAudioMeterInformation)c); }
    double max = 0, sum = 0; int cnt = 0; var end = DateTime.UtcNow.AddSeconds(sec);
    while (DateTime.UtcNow < end) { float pk = 0; foreach (var m in meters) { float v; m.GetPeakValue(out v); if (v > pk) pk = v; } if (pk > max) max = pk; sum += pk; cnt++; System.Threading.Thread.Sleep(100); }
    return "{\"found\":" + meters.Count + ",\"max\":" + max.ToString("F5") + ",\"mean\":" + (cnt > 0 ? sum / cnt : 0).ToString("F5") + ",\"samples\":" + cnt + "}";
  }
}
"@
if ($env:PLAYTEST_PID) { $p = Get-Process -Id ([int]$env:PLAYTEST_PID) -ErrorAction Stop } else { $p = Get-Process yunreal_player -ErrorAction Stop | Select-Object -First 1 }  # 다른 세션의 플레이어가 떠 있어도 내 것을 잰다
[Meter]::Run($p.Id, $Sec)
