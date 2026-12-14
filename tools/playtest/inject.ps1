# 상주 입력 주입기: stdin 한 줄 명령 "k <vk> <1|0>" / "m <buttons> <x> <y>" . 응답 "ok".
Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
public static class Inj { [DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint m, IntPtr w, IntPtr l); }
"@
$p = $null
while (-not $p) { $p = Get-Process yunreal_player -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1; if (-not $p) { Start-Sleep -Milliseconds 300 } }
$h = $p.MainWindowHandle
[Console]::Out.WriteLine("ready"); [Console]::Out.Flush()
while ($true) {
  $line = [Console]::In.ReadLine(); if ($null -eq $line) { break }
  $a = $line.Split(" ")
  if ($a[0] -eq "k") { [void][Inj]::PostMessageW($h, 0x8012, [IntPtr][int]$a[1], [IntPtr][int]$a[2]) }
  elseif ($a[0] -eq "m") { [void][Inj]::PostMessageW($h, 0x8011, [IntPtr][int]$a[1], [IntPtr][int64]((([int]$a[3] -band 0xFFFF) -shl 16) -bor ([int]$a[2] -band 0xFFFF))) }
  [Console]::Out.WriteLine("ok"); [Console]::Out.Flush()
}
