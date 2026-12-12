"""What this computer can do: memory and power (Linux and Windows; elsewhere the answers are None).

Used to keep the local AI from freezing a small laptop: the memory guard in local_ai, the model
suggested for the RAM, and no AI work on battery.
"""

from __future__ import annotations

import sys
from pathlib import Path

GIB = 2**30
# Ollama's qwen3.5 sizes: 4b is 3.1 GiB and needs about 4.5 GiB of free RAM while it answers;
# 2b-q4_K_M is 1.8 GiB (about 3 GiB). A Ryzen laptop "with 8 GB" shows 6-7.5 GiB: the built-in
# graphics take part of the RAM.
MODEL_BIG = "qwen3.5:4b"
MODEL_SMALL = "qwen3.5:2b-q4_K_M"
BIG_MODEL_RAM = 11 * GIB         # from this much RAM in total, the 4b model
LOCAL_AI_RAM = 5 * GIB           # below this, no local AI: the questions are made without it


def _windows_memory() -> tuple[int, int] | None:
    """(total, available) bytes of RAM from GlobalMemoryStatusEx."""
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.ullTotalPhys, status.ullAvailPhys


def _meminfo(key: str) -> int | None:
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith(key + ":"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def total_memory() -> int | None:
    """Bytes of RAM in the computer."""
    if sys.platform.startswith("win"):
        try:
            memory = _windows_memory()
        except (OSError, AttributeError):
            return None
        return memory[0] if memory else None
    return _meminfo("MemTotal")


def available_memory() -> int | None:
    """Bytes of RAM available without swapping."""
    if sys.platform.startswith("win"):
        try:
            memory = _windows_memory()
        except (OSError, AttributeError):
            return None
        return memory[1] if memory else None
    return _meminfo("MemAvailable")


def _windows_on_battery() -> bool | None:
    import ctypes

    class PowerStatus(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    status = PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    if status.BatteryFlag == 128:      # no battery: a desktop
        return False
    return {0: True, 1: False}.get(status.ACLineStatus)


def _linux_on_battery(root: Path = Path("/sys/class/power_supply")) -> bool | None:
    try:
        supplies = list(root.iterdir())
    except OSError:
        return None
    has_battery, plugged = False, False
    for supply in supplies:
        try:
            kind = (supply / "type").read_text().strip()
            if kind == "Battery":
                has_battery = True
            elif kind in ("Mains", "USB", "USB_C", "USB_PD") and (supply / "online").read_text().strip() == "1":
                plugged = True
        except OSError:
            continue
    if not has_battery:
        return False
    return not plugged


def on_battery() -> bool | None:
    """True when a laptop runs on its battery; False when plugged in or without a battery; None if unknown."""
    try:
        if sys.platform.startswith("win"):
            return _windows_on_battery()
        if sys.platform.startswith("linux"):
            return _linux_on_battery()
    except (OSError, AttributeError, ValueError):
        pass
    return None


def recommended_model(total: int | None = None) -> str | None:
    """The local model this computer's RAM can run without freezing; None: too little RAM for a local AI."""
    total = total_memory() if total is None else total
    if total is None or total >= BIG_MODEL_RAM:
        return MODEL_BIG
    if total >= LOCAL_AI_RAM:
        return MODEL_SMALL
    return None
