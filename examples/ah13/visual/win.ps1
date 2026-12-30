# Helpers for the real-screen evidence (AH-13): fix the VS Code window, capture it, send mouse input. Dot-source this file.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win {
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, int data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

$script:Width = 1600; $script:Height = 900; $script:Left = 120; $script:Top = 60

function Get-CodeWindow {
  # the Extension Development Host window of the fixture workspace
  $all = @(Get-Process Code -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
  $byTitle = $all | Where-Object { $_.MainWindowTitle -like '*fixture-workspace*' } | Select-Object -First 1
  if ($byTitle) { $byTitle } else { $all | Select-Object -First 1 }  # the title is empty while VS Code is busy; the only top-level Code window is the host
}

function Set-CodeWindow {
  $p = Get-CodeWindow
  if (-not $p) { throw 'no VS Code window with the fixture workspace' }
  [Win]::ShowWindow($p.MainWindowHandle, 9) | Out-Null          # restore
  [Win]::SetWindowPos($p.MainWindowHandle, [IntPtr]::Zero, $script:Left, $script:Top, $script:Width, $script:Height, 0x0040) | Out-Null
  [Win]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
  Start-Sleep -Milliseconds 400
}

function Save-Shot([string]$path) {
  $bmp = New-Object System.Drawing.Bitmap $script:Width, $script:Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($script:Left, $script:Top, 0, 0, $bmp.Size)
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $bmp.Dispose()
}

function Move-Mouse([int]$x, [int]$y) { [Win]::SetCursorPos($script:Left + $x, $script:Top + $y) | Out-Null }

# one wheel notch = 120; positive = away from the user (zoom in in most canvases). Optional modifier key held (0x11 Ctrl, 0x12 Alt).
function Send-Wheel([int]$notches, [byte]$modifier = 0) {
  if ($modifier) { [Win]::keybd_event($modifier, 0, 0, [UIntPtr]::Zero) }
  for ($i = 0; $i -lt [math]::Abs($notches); $i++) {
    [Win]::mouse_event(0x0800, 0, 0, [int](120 * [math]::Sign($notches)), [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 90
  }
  if ($modifier) { [Win]::keybd_event($modifier, 0, 2, [UIntPtr]::Zero) }
  Start-Sleep -Milliseconds 700
}

function Click-At([int]$x, [int]$y) {
  Move-Mouse $x $y; Start-Sleep -Milliseconds 150
  [Win]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 60
  [Win]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 500
}

function Send-Keys([string]$keys) { [System.Windows.Forms.SendKeys]::SendWait($keys); Start-Sleep -Milliseconds 600 }
