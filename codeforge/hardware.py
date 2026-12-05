"""Detección de hardware y ajuste automático de CodeForge.

Detecta SO, CPU (núcleos, AVX2/AVX-512/NEON), RAM, GPU (NVIDIA, AMD, Intel, Apple) con su VRAM y
versión de driver, y si hay Vulkan/CUDA/Metal utilizables. A partir de ello recomienda:

  * qué variante de llama.cpp usar (cuda, vulkan, metal, cpu)
  * qué modelo y cuantización caben en memoria
  * n_gpu_layers, n_ctx y número de hilos

Solo usa la biblioteca estándar y herramientas del propio sistema si existen
(nvidia-smi, rocm-smi, lspci, vulkaninfo, wmic/PowerShell, sysctl, system_profiler).
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field

# Versión mínima de driver NVIDIA para los binarios CUDA 12.x de llama.cpp (tabla oficial de CUDA)
CUDA12_MIN_DRIVER = {"windows": (528, 33), "linux": (525, 60)}
CUDA124_MIN_DRIVER = {"windows": (551, 61), "linux": (550, 54)}


@dataclass
class GPU:
    vendor: str                 # nvidia | amd | intel | apple | other
    name: str
    vram_mb: int = 0            # 0 = desconocida / memoria compartida
    driver: str = ""
    cuda: str = ""              # versión CUDA que soporta el driver (NVIDIA)
    unified: bool = False       # memoria unificada (Apple Silicon, iGPU)


@dataclass
class Hardware:
    os: str
    arch: str
    termux: bool
    cpu: str
    cores: int
    threads: int
    cpu_flags: list[str]
    ram_mb: int
    gpus: list[GPU] = field(default_factory=list)
    vulkan: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def best_gpu(self) -> GPU | None:
        dedicated = [g for g in self.gpus if g.vendor in ("nvidia", "amd", "intel", "apple")]
        return max(dedicated, key=lambda g: (g.vendor == "nvidia", g.vram_mb), default=None)


# ---------------------------------------------------------------- utilidades
def _run(cmd: list[str], timeout: int = 15) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return p.stdout if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _os_name() -> str:
    if "com.termux" in os.environ.get("PREFIX", "") or os.path.isdir("/data/data/com.termux"):
        return "android"
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def _arch() -> str:
    m = platform.machine().lower()
    return {"amd64": "x86_64", "x64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}.get(m, m)


# ---------------------------------------------------------------- parsers (probados con salidas reales)
def parse_nvidia_smi(out: str) -> list[GPU]:
    """Salida de: nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits"""
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            try:
                vram = int(float(parts[1]))
            except ValueError:
                vram = 0
            gpus.append(GPU("nvidia", parts[0], vram, parts[2]))
    return gpus


def parse_nvidia_cuda_version(out: str) -> str:
    m = re.search(r"CUDA Version:\s*([\d.]+)", out)
    return m.group(1) if m else ""


def parse_lspci(out: str) -> list[GPU]:
    gpus = []
    for line in out.splitlines():
        if not re.search(r"VGA compatible controller|3D controller|Display controller", line):
            continue
        desc = line.split(":", 2)[-1].strip()
        low = desc.lower()
        vendor = ("nvidia" if "nvidia" in low else "amd" if ("amd" in low or "ati " in low or "radeon" in low)
                  else "intel" if "intel" in low else "other")
        gpus.append(GPU(vendor, desc))
    return gpus


def parse_windows_gpus(out: str) -> list[GPU]:
    """JSON de: Get-CimInstance Win32_VideoController | Select Name,AdapterRAM,DriverVersion,AdapterCompatibility"""
    try:
        data = json.loads(out or "[]")
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        data = [data]
    gpus = []
    for d in data:
        name = d.get("Name") or ""
        comp = (d.get("AdapterCompatibility") or "") + " " + name
        low = comp.lower()
        vendor = ("nvidia" if "nvidia" in low else "amd" if ("amd" in low or "advanced micro" in low or "radeon" in low)
                  else "intel" if "intel" in low else "other")
        if "microsoft basic" in low or "remote" in low:
            continue
        ram = d.get("AdapterRAM") or 0
        vram = int(ram) // (1024 * 1024) if isinstance(ram, (int, float)) and ram > 0 else 0
        gpus.append(GPU(vendor, name, vram, str(d.get("DriverVersion") or "")))
    return gpus


def nvidia_driver_tuple(driver: str, os_name: str) -> tuple[int, int]:
    """'560.94' -> (560, 94). En Windows la versión del controlador '32.0.15.6094' equivale a 560.94."""
    nums = [int(x) for x in re.findall(r"\d+", driver)]
    if os_name == "windows" and len(nums) == 4 and nums[0] >= 10:   # formato WDDM
        tail = f"{nums[2] % 10}{nums[3]:04d}"
        return int(tail[:3]), int(tail[3:])
    return (nums[0], nums[1]) if len(nums) >= 2 else (nums[0], 0) if nums else (0, 0)


# ---------------------------------------------------------------- detección
def detect() -> Hardware:
    os_name, arch = _os_name(), _arch()
    hw = Hardware(os=os_name, arch=arch, termux=os_name == "android", cpu=platform.processor() or arch,
                  cores=os.cpu_count() or 1, threads=os.cpu_count() or 1, cpu_flags=[], ram_mb=_ram_mb(os_name))
    _cpu_info(hw)
    if os_name == "windows":
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if ps:
            out = _run([ps, "-NoProfile", "-Command",
                        "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion,"
                        "AdapterCompatibility | ConvertTo-Json"])
            hw.gpus = parse_windows_gpus(out)
    elif os_name == "macos":
        if arch == "arm64":
            hw.gpus = [GPU("apple", _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or "Apple Silicon",
                           vram_mb=int(hw.ram_mb * 0.66), unified=True)]
        else:
            out = _run(["system_profiler", "SPDisplaysDataType"], timeout=30)
            for m in re.finditer(r"Chipset Model:\s*(.+)", out):
                name = m.group(1).strip()
                low = name.lower()
                hw.gpus.append(GPU("amd" if "amd" in low or "radeon" in low else "intel" if "intel" in low else "other", name))
    elif os_name == "linux":
        hw.gpus = parse_lspci(_run(["lspci"])) if shutil.which("lspci") else []
    # NVIDIA: nvidia-smi da datos exactos (en todos los SO)
    smi = shutil.which("nvidia-smi") or (r"C:\Windows\System32\nvidia-smi.exe" if os_name == "windows" else None)
    if smi and os.path.exists(smi):
        nv = parse_nvidia_smi(_run([smi, "--query-gpu=name,memory.total,driver_version",
                                    "--format=csv,noheader,nounits"]))
        if nv:
            cuda = parse_nvidia_cuda_version(_run([smi]))
            for g in nv:
                g.cuda = cuda
            hw.gpus = [g for g in hw.gpus if g.vendor != "nvidia"] + nv
    # AMD en Linux: VRAM vía sysfs
    if os_name == "linux":
        for card in sorted(os.listdir("/sys/class/drm")) if os.path.isdir("/sys/class/drm") else []:
            p = f"/sys/class/drm/{card}/device/mem_info_vram_total"
            if os.path.exists(p):
                try:
                    vram = int(open(p).read()) // (1024 * 1024)
                except (OSError, ValueError):
                    continue
                for g in hw.gpus:
                    if g.vendor == "amd" and not g.vram_mb:
                        g.vram_mb = vram
                        break
        for g in hw.gpus:
            if g.vendor == "intel" and not g.vram_mb:
                g.unified = True
    hw.vulkan = _has_vulkan(os_name)
    return hw


def _ram_mb(os_name: str) -> int:
    try:
        import psutil  # type: ignore

        return psutil.virtual_memory().total // (1024 * 1024)
    except Exception:  # noqa: BLE001
        pass
    if os_name in ("linux", "android"):
        try:
            for line in open("/proc/meminfo"):
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) // 1024
        except OSError:
            pass
    if os_name == "macos":
        out = _run(["sysctl", "-n", "hw.memsize"]).strip()
        return int(out) // (1024 * 1024) if out.isdigit() else 0
    if os_name == "windows":
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        ms = MS()
        ms.dwLength = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):  # type: ignore[attr-defined]
            return ms.ullTotalPhys // (1024 * 1024)
    return 0


def _cpu_info(hw: Hardware) -> None:
    if hw.os in ("linux", "android") and os.path.exists("/proc/cpuinfo"):
        txt = open("/proc/cpuinfo", errors="ignore").read()
        m = re.search(r"model name\s*:\s*(.+)", txt) or re.search(r"Hardware\s*:\s*(.+)", txt)
        if m:
            hw.cpu = m.group(1).strip()
        flags = set((re.search(r"^(?:flags|Features)\s*:\s*(.+)$", txt, re.M) or [None, ""])[1].split())
        hw.cpu_flags = sorted(f for f in ("avx", "avx2", "avx512f", "fma", "f16c", "neon", "asimd", "sve", "dotprod",
                                          "asimddp", "i8mm") if f in flags)
        phys = {(a, b) for a, b in re.findall(r"physical id\s*:\s*(\d+).*?core id\s*:\s*(\d+)", txt, re.S)}
        if phys:
            hw.cores = len(phys)
    elif hw.os == "macos":
        hw.cpu = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or hw.cpu
        pc = _run(["sysctl", "-n", "hw.perflevel0.physicalcpu"]).strip() or _run(["sysctl", "-n", "hw.physicalcpu"]).strip()
        hw.cores = int(pc) if pc.isdigit() else hw.cores
        if hw.arch == "arm64":
            hw.cpu_flags = ["neon", "dotprod"]
    elif hw.os == "windows":
        hw.cpu = platform.processor() or hw.cpu
        hw.cores = max(1, (os.cpu_count() or 2) // 2)


# núcleos de eficiencia de ARM (Cortex-A53, A35, A55, A510, A520): frenan a llama.cpp si entran en el reparto
_LITTLE_PARTS = {"0xd03", "0xd04", "0xd05", "0xd46", "0xd80"}


def fast_cores(cpuinfo: str | None = None, capacity: list[int] | None = None,
               max_freq: list[int] | None = None) -> list[int]:
    """Núcleos rápidos de un ARM big.LITTLE (Snapdragon 865 … 8 Elite): cpu_capacity, tipo de núcleo o frecuencia.

    Igual que Tuner.java de la app Android. Devuelve [] si no se puede saber."""
    base = "/sys/devices/system/cpu"
    if capacity is None or max_freq is None:
        capacity, max_freq = [], []
        i = 0
        while os.path.isdir(f"{base}/cpu{i}"):
            for path, out in ((f"{base}/cpu{i}/cpu_capacity", capacity), (f"{base}/cpu{i}/cpufreq/cpuinfo_max_freq", max_freq)):
                try:
                    out.append(int(open(path).read().strip()))
                except (OSError, ValueError):
                    out.append(0)
            i += 1
    if cpuinfo is None:
        try:
            cpuinfo = open("/proc/cpuinfo", errors="ignore").read()
        except OSError:
            cpuinfo = ""
    n = max(len(capacity), len(max_freq))
    little: dict[int, bool] = {}
    cur, impl = -1, ""
    for line in cpuinfo.splitlines():
        k, _, v = (x.strip() for x in line.partition(":"))
        if k == "processor":
            cur = int(v) if v.isdigit() else -1
        elif k == "CPU implementer":
            impl = v.lower()
        elif k == "CPU part" and cur >= 0:
            little[cur] = impl == "0x41" and v.lower() in _LITTLE_PARTS
    n = max(n, len(little))
    if n == 0:
        return []
    cap_max, f_max = max(capacity or [0]), max(max_freq or [0])
    have_cap = cap_max > 0 and len(capacity) == n and all(c > 0 for c in capacity)
    have_parts = len(little) == n
    fast = []
    for i in range(n):
        if have_cap:
            ok = capacity[i] * 100 >= cap_max * 45 and not (have_parts and little[i])
        elif have_parts:
            ok = not little[i]
        elif f_max and i < len(max_freq):
            ok = max_freq[i] * 10 >= f_max * 8
        else:
            ok = True
        if ok:
            fast.append(i)
    return fast or list(range(n))


def _has_vulkan(os_name: str) -> bool:
    if shutil.which("vulkaninfo"):
        return bool(_run(["vulkaninfo", "--summary"], timeout=20))
    if os_name == "windows":
        return os.path.exists(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "vulkan-1.dll"))
    if os_name in ("linux", "android"):
        libs = ["/usr/lib/x86_64-linux-gnu/libvulkan.so.1", "/usr/lib64/libvulkan.so.1", "/usr/lib/libvulkan.so.1",
                "/usr/lib/aarch64-linux-gnu/libvulkan.so.1", "/system/lib64/libvulkan.so"]
        return any(os.path.exists(p) for p in libs)
    return False


# ---------------------------------------------------------------- recomendaciones
MODELS = [
    # (memoria mínima en MB para el modelo + contexto, repos candidatos (en orden), cuantización, visión)
    # ≥ 20 GB: Qwen3-Coder-30B-A3B (MoE, solo 3B activos por token: rápido incluso en CPU), el mejor modelo
    # abierto para agentes de programación de su tamaño. Sin visión; si no se puede descargar, el de visión.
    (20000, ["unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF", "ggml-org/Qwen2.5-VL-7B-Instruct-GGUF"], "Q4_K_M", False),
    (14000, ["ggml-org/Qwen2.5-VL-7B-Instruct-GGUF", "unsloth/Qwen2.5-VL-7B-Instruct-GGUF"], "Q8_0", True),
    (7000, ["ggml-org/Qwen2.5-VL-7B-Instruct-GGUF", "unsloth/Qwen2.5-VL-7B-Instruct-GGUF"], "Q4_K_M", True),
    (4500, ["ggml-org/Qwen2.5-VL-3B-Instruct-GGUF", "unsloth/Qwen2.5-VL-3B-Instruct-GGUF"], "Q4_K_M", True),
    (0, ["Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF", "bartowski/Qwen2.5-Coder-1.5B-Instruct-GGUF"], "Q4_K_M", False),
]


def recommend(hw: Hardware) -> dict:
    gpu = hw.best_gpu
    os_name = hw.os
    backend, reasons = "cpu", []
    if gpu and gpu.vendor == "nvidia":
        drv = nvidia_driver_tuple(gpu.driver, os_name)
        key = "windows" if os_name == "windows" else "linux"
        if drv >= CUDA12_MIN_DRIVER[key]:
            backend = "cuda"
            reasons.append(f"NVIDIA {gpu.name} con driver {gpu.driver} (CUDA {gpu.cuda or '12+'})")
        elif hw.vulkan:
            backend = "vulkan"
            reasons.append(f"driver NVIDIA {gpu.driver} demasiado antiguo para CUDA 12: se usa Vulkan "
                           "(actualiza con `codeforge drivers --install` para ganar rendimiento)")
        else:
            reasons.append("GPU NVIDIA sin driver utilizable: se usa CPU")
    elif gpu and gpu.vendor == "apple":
        backend = "metal"
        reasons.append("Apple Silicon: Metal con memoria unificada")
    elif gpu and gpu.vendor in ("amd", "intel") and hw.vulkan and os_name != "android":
        backend = "vulkan"
        reasons.append(f"{gpu.vendor.upper()} {gpu.name}: Vulkan")
    elif os_name == "android":
        reasons.append("Android: CPU (Vulkan en móviles suele ser más lento que la CPU con llama.cpp)")
    else:
        reasons.append("sin GPU aprovechable: CPU" + (" (AVX2)" if "avx2" in hw.cpu_flags else ""))

    # memoria disponible para el modelo
    if backend in ("cuda", "vulkan") and gpu and gpu.vram_mb and not gpu.unified:
        budget = gpu.vram_mb - 700
    elif backend == "metal" and gpu:
        budget = gpu.vram_mb
    else:
        budget = int(hw.ram_mb * (0.45 if os_name == "android" else 0.55))
    tier = next(m for m in MODELS if budget >= m[0])
    on_gpu = backend != "cpu"
    # el agente necesita ≥ 8 K: el prompt (reglas + catálogo de herramientas + historial) ronda 3–6 K tokens
    n_ctx = 32768 if budget >= 20000 else 16384 if budget >= 9000 else 8192
    return {
        "backend": backend, "reasons": reasons, "memory_budget_mb": budget,
        "model_repos": tier[1], "quant": tier[2], "vision": tier[3],
        "n_gpu_layers": -1 if on_gpu else 0, "n_ctx": n_ctx,
        "threads": _android_threads(hw) if os_name == "android" else max(1, hw.cores - (1 if hw.cores > 4 else 0)),
        "extra_args": _android_args() if os_name == "android" else [],
        "llama_variant": backend,
    }


def _android_threads(hw: Hardware) -> int:
    fast = fast_cores()
    return max(2, min(len(fast), 8)) if fast else min(4, hw.cores)


def _android_args() -> list[str]:
    """Snapdragon 8 y similares: hilos fijados a los núcleos rápidos, caché KV en q8_0, reutilizar el prompt."""
    args = ["-np", "1", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--cache-reuse", "256"]
    fast = fast_cores()
    total = os.cpu_count() or len(fast)
    if fast and len(fast) < total:
        mask = hex(sum(1 << i for i in fast))
        args += ["-C", mask, "-Cb", mask, "-tb", str(len(fast))]
    return args


def report(hw: Hardware | None = None) -> str:
    hw = hw or detect()
    rec = recommend(hw)
    lines = [f"Sistema : {hw.os} {hw.arch}{' (Termux)' if hw.termux else ''}",
             f"CPU     : {hw.cpu} · {hw.cores} núcleos / {hw.threads} hilos · {' '.join(hw.cpu_flags) or '-'}",
             f"RAM     : {hw.ram_mb / 1024:.1f} GB",
             f"Vulkan  : {'sí' if hw.vulkan else 'no'}"]
    for g in hw.gpus or []:
        mem = f"{g.vram_mb / 1024:.1f} GB" if g.vram_mb else ("compartida" if g.unified else "?")
        lines.append(f"GPU     : [{g.vendor}] {g.name} · {mem} · driver {g.driver or '?'}"
                     + (f" · CUDA {g.cuda}" if g.cuda else ""))
    if not hw.gpus:
        lines.append("GPU     : ninguna detectada")
    lines += ["", f"Aceleración elegida : {rec['backend']}  ({'; '.join(rec['reasons'])})",
              f"Modelo recomendado  : {rec['model_repos'][0]} [{rec['quant']}]{' con visión' if rec['vision'] else ''}",
              f"Ajustes             : n_gpu_layers={rec['n_gpu_layers']} n_ctx={rec['n_ctx']} hilos={rec['threads']}"]
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
