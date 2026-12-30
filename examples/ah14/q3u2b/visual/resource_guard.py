#!/usr/bin/env python3
"""Windows resource guard for UI verification runs (AH-14). The Peephole guard values are Linux-specific (PSI); this is the conservative Windows counterpart:
enough free memory, an idle-enough CPU and no other VS Code instance, so that one Electron host runs at a time and the user's PC stays usable. Exit 0 = go."""
import json
import subprocess
import sys

MIN_FREE_MB = 3000
MAX_CPU_PCT = 70


def ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60).stdout.strip()


free_mb = int(float(ps("(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory")) / 1024)
cpu = float(ps("(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average") or 0)
code = int(ps("@(Get-Process Code -ErrorAction SilentlyContinue).Count") or 0)
ok = free_mb >= MIN_FREE_MB and cpu <= MAX_CPU_PCT and code == 0
print(json.dumps({"freeMemMb": free_mb, "cpuPct": cpu, "otherCodeProcesses": code, "limits": {"minFreeMb": MIN_FREE_MB, "maxCpuPct": MAX_CPU_PCT}, "go": ok}))
sys.exit(0 if ok else 3)
