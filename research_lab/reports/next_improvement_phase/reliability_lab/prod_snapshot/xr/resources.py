"""Machine resources without extra packages (Windows GlobalMemoryStatusEx via ctypes; safe fallback elsewhere)."""

import ctypes
import os
import platform
import shutil


class _MEMSTAT(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def memory_mb() -> dict:
    if platform.system() == "Windows":
        st = _MEMSTAT()
        st.dwLength = ctypes.sizeof(_MEMSTAT)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return {"total": st.ullTotalPhys // 2**20, "free": st.ullAvailPhys // 2**20}
    return {"total": None, "free": None}


def disk_free_gb(path: str = ".") -> float:
    return round(shutil.disk_usage(path).free / 2**30, 1)


def snapshot(path: str = ".") -> dict:
    m = memory_mb()
    return {"cpu": platform.processor() or platform.machine(), "logical_cpus": os.cpu_count(),
            "ram_total_mb": m["total"], "ram_free_mb": m["free"], "disk_free_gb": disk_free_gb(path),
            "python": platform.python_version(), "os": platform.platform()}


def enough_memory(min_free_mb: int) -> bool:
    free = memory_mb()["free"]
    return free is None or free >= min_free_mb
