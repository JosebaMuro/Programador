"""PyBox — lanzador para Windows basado en Job Objects (solo biblioteca estándar).

El lanzador se mete a sí mismo en un Job Object con límites y después ejecuta el
comando: todos los procesos hijos heredan el Job, de modo que:
  * memoria total, nº de procesos y tiempo de CPU quedan limitados
  * si el lanzador muere (timeout), el Job se cierra y TODOS sus procesos mueren
  * restricciones de interfaz: sin portapapeles, sin cambiar de escritorio, sin apagar
    el equipo ni modificar parámetros del sistema
La red se corta con un proxy inexistente (Windows no ofrece aislamiento de red ni de
ficheros sin privilegios desde Python puro; para eso usa WSL, donde PyBox funciona completo).
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
from ctypes import wintypes

JOB_OBJECT_LIMIT_JOB_TIME = 0x4
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JobObjectBasicUIRestrictions = 4
JobObjectExtendedLimitInformation = 9
UI_LIMITS = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x40 | 0x80  # handles, clipboard r/w, sysparams, display, atoms, desktop, exitwindows


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class UI_RESTRICTIONS(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", wintypes.DWORD)]


def main() -> None:
    spec = json.loads(sys.argv[1])
    lim = spec["limits"]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

    job = k32.CreateJobObjectW(None, None)
    if not job:
        sys.stderr.write(f"[pybox] CreateJobObject falló ({ctypes.get_last_error()})\n")
        sys.exit(125)
    info = EXTENDED_LIMIT()
    flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
    if lim.get("memory_mb"):
        flags |= JOB_OBJECT_LIMIT_JOB_MEMORY
        info.JobMemoryLimit = lim["memory_mb"] * 1024 * 1024
    if lim.get("pids"):
        flags |= JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        info.BasicLimitInformation.ActiveProcessLimit = lim["pids"] + 2  # + lanzador y cmd.exe
    if lim.get("cpu_seconds"):
        flags |= JOB_OBJECT_LIMIT_JOB_TIME
        info.BasicLimitInformation.PerJobUserTimeLimit = lim["cpu_seconds"] * 10_000_000
    info.BasicLimitInformation.LimitFlags = flags
    if not k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
        sys.stderr.write(f"[pybox] SetInformationJobObject falló ({ctypes.get_last_error()})\n")
        sys.exit(125)
    ui = UI_RESTRICTIONS(UI_LIMITS)
    k32.SetInformationJobObject(job, JobObjectBasicUIRestrictions, ctypes.byref(ui), ctypes.sizeof(ui))
    if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        sys.stderr.write(f"[pybox] AssignProcessToJobObject falló ({ctypes.get_last_error()})\n")
        sys.exit(125)
    r = subprocess.run(spec["command"], shell=True, cwd=spec["cwd"], env=spec["env"])
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
