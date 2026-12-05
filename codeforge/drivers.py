"""Comprobación e instalación de drivers de GPU desde fuentes oficiales.

``codeforge drivers``                  comprueba y explica (no cambia nada)
``codeforge drivers --install``        instala/actualiza (pide administrador UNA vez)
``codeforge drivers --install --dry-run``  muestra exactamente qué haría

Fuentes y verificación, por plataforma:

| Plataforma | Fuente | Verificación |
|---|---|---|
| Windows (NVIDIA/AMD/Intel) | Canal de drivers de Windows Update: drivers WHQL publicados por el propio fabricante | Firma WHQL/Authenticode comprobada por Windows; además se exige que el fabricante del driver coincida con el de la GPU |
| Linux + NVIDIA | Repositorio oficial de NVIDIA (developer.download.nvidia.com), paquete ``cuda-drivers`` | Paquetes firmados con la clave GPG de NVIDIA (apt/dnf la comprueban); el paquete del llavero se valida (mantenedor NVIDIA) |
| Linux + AMD | ``amdgpu-install`` de repo.radeon.com (AMD) | Descarga HTTPS de AMD; los paquetes que instala vienen del repositorio de AMD firmado con GPG |
| Linux + Intel | Intel publica sus drivers gráficos en Mesa/kernel; se instalan los paquetes Mesa Vulkan de la distribución | Firma GPG de la distribución |
| macOS / Android | Los drivers forman parte del sistema | No hay nada que instalar |

Tras instalar un driver hay que reiniciar; después, ``codeforge setup --llama`` vuelve a elegir la
variante de llama.cpp más rápida para el driver nuevo.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

from codeforge.hardware import CUDA124_MIN_DRIVER, CUDA12_MIN_DRIVER, Hardware, detect, nvidia_driver_tuple

OFFICIAL_PAGES = {
    "nvidia": "https://www.nvidia.com/Download/index.aspx",
    "amd": "https://www.amd.com/en/support/download/drivers.html",
    "intel": "https://www.intel.com/content/www/us/en/support/detect.html",
}
WU_MANUFACTURER = {"nvidia": "NVIDIA", "amd": "Advanced Micro Devices", "intel": "Intel"}


@dataclass
class Finding:
    vendor: str
    gpu: str
    status: str            # ok | update | missing | none
    current: str
    message: str
    official: str = ""


@dataclass
class Plan:
    description: str
    commands: list[list[str]] = field(default_factory=list)
    powershell: str = ""   # Windows: script que se ejecuta elevado
    reboot: bool = True


# ---------------------------------------------------------------- comprobación
def check(hw: Hardware | None = None) -> list[Finding]:
    hw = hw or detect()
    out: list[Finding] = []
    if hw.os in ("macos", "android"):
        return [Finding("system", "GPU integrada en el sistema", "none", "",
                        "En macOS y Android los drivers gráficos vienen con el sistema: no hay nada que instalar.")]
    if not hw.gpus:
        return [Finding("none", "sin GPU", "none", "", "No se detectó GPU dedicada: CodeForge usará la CPU.")]
    key = "windows" if hw.os == "windows" else "linux"
    for g in hw.gpus:
        page = OFFICIAL_PAGES.get(g.vendor, "")
        if g.vendor == "nvidia":
            if not g.driver:
                out.append(Finding("nvidia", g.name, "missing", "",
                                   "GPU NVIDIA sin driver propietario: no se puede usar CUDA.", page))
                continue
            v = nvidia_driver_tuple(g.driver, hw.os)
            if v < CUDA12_MIN_DRIVER[key]:
                out.append(Finding("nvidia", g.name, "update", g.driver,
                                   f"Driver {g.driver} anterior al mínimo para CUDA 12 "
                                   f"({'.'.join(map(str, CUDA12_MIN_DRIVER[key]))}): ahora se usa Vulkan/CPU.", page))
            elif v < CUDA124_MIN_DRIVER[key]:
                out.append(Finding("nvidia", g.name, "update", g.driver,
                                   f"Funciona con CUDA, pero un driver ≥ {'.'.join(map(str, CUDA124_MIN_DRIVER[key]))} "
                                   "da mejor rendimiento con los binarios actuales de llama.cpp.", page))
            else:
                out.append(Finding("nvidia", g.name, "ok", g.driver, "Driver al día para CUDA 12.4+.", page))
        elif g.vendor in ("amd", "intel"):
            if hw.vulkan:
                out.append(Finding(g.vendor, g.name, "ok", g.driver or "Vulkan disponible",
                                   "Vulkan disponible: llama.cpp puede usar la GPU.", page))
            else:
                out.append(Finding(g.vendor, g.name, "missing", g.driver,
                                   "No hay Vulkan: falta el driver gráfico o su soporte Vulkan.", page))
    return out or [Finding("other", "GPU no compatible", "none", "", "La GPU detectada no se usa para IA.")]


# ---------------------------------------------------------------- planes de instalación
def _os_release() -> dict:
    data = {}
    try:
        for line in open("/etc/os-release"):
            if "=" in line:
                k, v = line.rstrip().split("=", 1)
                data[k] = v.strip('"')
    except OSError:
        pass
    return data


def nvidia_repo_id(osr: dict, arch: str) -> tuple[str, str] | None:
    """('ubuntu2404', 'x86_64') para el repositorio oficial de NVIDIA, o None si la distro no está soportada."""
    distro, ver = osr.get("ID", ""), osr.get("VERSION_ID", "")
    like = osr.get("ID_LIKE", "")
    narch = "x86_64" if arch == "x86_64" else "sbsa" if arch == "arm64" else None
    if not narch:
        return None
    if distro in ("ubuntu", "pop", "linuxmint", "elementary", "zorin") or ("ubuntu" in like and osr.get("UBUNTU_CODENAME")):
        base = {"noble": "2404", "jammy": "2204", "focal": "2004"}.get(osr.get("UBUNTU_CODENAME", ""), ver.replace(".", ""))
        return (f"ubuntu{base}", narch) if base in ("2004", "2204", "2404") else None
    if distro == "debian" and ver.split(".")[0] in ("11", "12"):
        return f"debian{ver.split('.')[0]}", narch
    if distro == "fedora" and ver.isdigit():
        return f"fedora{ver}", narch
    if distro in ("rhel", "rocky", "almalinux", "centos") and ver.split(".")[0] in ("8", "9"):
        return f"rhel{ver.split('.')[0]}", narch
    return None


def plan(hw: Hardware | None = None) -> list[Plan]:
    hw = hw or detect()
    findings = [f for f in check(hw) if f.status in ("update", "missing")]
    if not findings:
        return []
    vendors = {f.vendor for f in findings}
    plans: list[Plan] = []
    if hw.os == "windows":
        makers = " -or ".join(f"$_.DriverManufacturer -like '*{WU_MANUFACTURER[v]}*'" for v in vendors if v in WU_MANUFACTURER)
        ps = f"""$ErrorActionPreference = 'Stop'
Write-Host 'Buscando drivers gráficos del fabricante en Windows Update...'
$s = New-Object -ComObject Microsoft.Update.Session
$searcher = $s.CreateUpdateSearcher()
$searcher.ServiceID = '7971f918-a847-4430-9279-4a52d1efe18d'   # Microsoft Update (incluye drivers)
$searcher.SearchScope = 1
$r = $searcher.Search("IsInstalled=0 and Type='Driver' and IsHidden=0")
$list = New-Object -ComObject Microsoft.Update.UpdateColl
foreach ($u in $r.Updates) {{
  if ($u.DriverClass -eq 'Display' -and ({makers or '$true'})) {{
    Write-Host ('  ' + $u.Title + '  [' + $u.DriverManufacturer + ' ' + $u.DriverVerDate + ']')
    [void]$list.Add($u)
  }}
}}
if ($list.Count -eq 0) {{ Write-Host 'Windows Update no ofrece un driver más nuevo. Página oficial del fabricante:'; exit 3 }}
$d = $s.CreateUpdateDownloader(); $d.Updates = $list; [void]$d.Download()
$i = $s.CreateUpdateInstaller(); $i.Updates = $list; $res = $i.Install()
Write-Host ('Resultado: ' + $res.ResultCode + '  (2 = correcto). Reinicio necesario: ' + $res.RebootRequired)
exit ([int]($res.ResultCode -ne 2))
"""
        plans.append(Plan("Instalar desde Windows Update el driver gráfico WHQL publicado por "
                          + ", ".join(WU_MANUFACTURER[v] for v in vendors if v in WU_MANUFACTURER)
                          + " (firmado y verificado por Windows).", powershell=ps))
        return plans
    if hw.os != "linux":
        return []
    osr = _os_release()
    apt, dnf = shutil.which("apt-get"), shutil.which("dnf")
    if "nvidia" in vendors:
        rid = nvidia_repo_id(osr, hw.arch)
        if not rid:
            plans.append(Plan(f"Tu distribución ({osr.get('PRETTY_NAME', '?')}) no está en el repositorio oficial de "
                              f"NVIDIA. Usa el driver de tu distribución o el instalador de {OFFICIAL_PAGES['nvidia']}"))
        else:
            repo = f"https://developer.download.nvidia.com/compute/cuda/repos/{rid[0]}/{rid[1]}"
            if rid[0].startswith(("ubuntu", "debian")) and apt:
                kr = os.path.join(tempfile.gettempdir(), "cuda-keyring.deb")
                plans.append(Plan("Añadir el repositorio oficial de NVIDIA (paquetes firmados con su clave GPG) e "
                                  "instalar cuda-drivers.", [
                                      ["curl", "-fsSL", "-o", kr, f"{repo}/cuda-keyring_1.1-1_all.deb"],
                                      ["__verify_deb_maintainer__", kr, "NVIDIA"],
                                      ["dpkg", "-i", kr],
                                      ["apt-get", "update"],
                                      ["apt-get", "install", "-y", "cuda-drivers"]]))
            elif dnf:
                plans.append(Plan("Añadir el repositorio oficial de NVIDIA (gpgcheck activado) e instalar cuda-drivers.", [
                    ["__dnf_add_repo__", f"{repo}/cuda-{rid[0]}.repo"],
                    ["dnf", "-y", "install", "cuda-drivers"]]))
    if "amd" in vendors:
        code = osr.get("UBUNTU_CODENAME") or osr.get("VERSION_CODENAME", "")
        if apt and code:
            plans.append(Plan("Instalar amdgpu-install desde repo.radeon.com (AMD) y los drivers gráficos con "
                              "soporte Vulkan desde el repositorio firmado de AMD.", [
                                  ["__amdgpu_install__", code],
                                  ["amdgpu-install", "-y", "--usecase=graphics"]]))
        else:
            plans.append(Plan(f"Para tu distribución usa los drivers de {OFFICIAL_PAGES['amd']} o los paquetes Mesa (RADV)."))
    if "intel" in vendors:
        if apt:
            plans.append(Plan("Intel distribuye sus drivers gráficos de Linux a través de Mesa: instalar el soporte "
                              "Vulkan de la distribución (paquetes firmados).",
                              [["apt-get", "install", "-y", "mesa-vulkan-drivers", "libvulkan1"]], reboot=False))
        elif dnf:
            plans.append(Plan("Instalar Mesa Vulkan (driver de Intel) de la distribución.",
                              [["dnf", "-y", "install", "mesa-vulkan-drivers", "vulkan-loader"]], reboot=False))
    return plans


# ---------------------------------------------------------------- ejecución
def _admin_prefix() -> list[str]:
    if os.name == "nt" or os.geteuid() == 0:
        return []
    if shutil.which("sudo"):
        return ["sudo"]
    if shutil.which("pkexec"):
        return ["pkexec"]
    raise RuntimeError("Se necesitan permisos de administrador y no hay sudo ni pkexec")


def _special(cmd: list[str], admin: list[str], dry: bool) -> None:
    import re
    import urllib.request

    if cmd[0] == "__verify_deb_maintainer__":
        if dry:
            print(f"  · comprobar que {cmd[1]} lo mantiene {cmd[2]}")
            return
        out = subprocess.run(["dpkg-deb", "-f", cmd[1], "Maintainer"], capture_output=True, text=True).stdout
        if cmd[2].lower() not in out.lower():
            raise RuntimeError(f"El paquete descargado no está firmado/mantenido por {cmd[2]}: {out!r}")
        print(f"  ✓ paquete de {out.strip()}")
    elif cmd[0] == "__dnf_add_repo__":
        tries = [["dnf", "config-manager", "addrepo", f"--from-repofile={cmd[1]}"],
                 ["dnf", "config-manager", "--add-repo", cmd[1]]]
        if dry:
            print(f"  · {' '.join(admin + tries[0])}  (o la sintaxis de dnf4)")
            return
        if not any(subprocess.run(admin + t).returncode == 0 for t in tries):
            raise RuntimeError("No se pudo añadir el repositorio de NVIDIA")
    elif cmd[0] == "__amdgpu_install__":
        base = f"https://repo.radeon.com/amdgpu-install/latest/ubuntu/{cmd[1]}/"
        if dry:
            print(f"  · descargar el .deb de amdgpu-install listado en {base} e instalarlo con apt")
            return
        html = urllib.request.urlopen(base, timeout=60).read().decode()
        debs = sorted(set(re.findall(r'href="(amdgpu-install_[^"]+_all\.deb)"', html)))
        if not debs:
            raise RuntimeError(f"No se encontró amdgpu-install en {base}")
        dest = os.path.join(tempfile.gettempdir(), debs[-1])
        urllib.request.urlretrieve(base + debs[-1], dest)
        maint = subprocess.run(["dpkg-deb", "-f", dest, "Maintainer"], capture_output=True, text=True).stdout
        if "amd" not in maint.lower():
            raise RuntimeError(f"Paquete inesperado (mantenedor {maint!r})")
        for c in (["apt-get", "install", "-y", dest], ["apt-get", "update"]):
            if subprocess.run(admin + c).returncode != 0:
                raise RuntimeError("Falló la instalación de amdgpu-install")


def install(dry_run: bool = False, hw: Hardware | None = None) -> int:
    hw = hw or detect()
    plans = plan(hw)
    if not plans:
        print("✓ No hace falta instalar ni actualizar drivers.")
        return 0
    if hw.os == "windows":
        p = plans[0]
        print(p.description)
        if dry_run:
            print("\n--- script que se ejecutaría como administrador ---\n" + p.powershell)
            return 0
        script = os.path.join(tempfile.gettempdir(), "codeforge_drivers.ps1")
        with open(script, "w", encoding="utf-8-sig") as f:
            f.write(p.powershell)
        print("Se abrirá UNA petición de administrador (UAC)…")
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"$p = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList "
                            f"'-NoProfile','-ExecutionPolicy','Bypass','-File','{script}'; exit $p.ExitCode"])
        if r.returncode == 3:
            for f in check(hw):
                if f.official:
                    print(f"  {f.vendor}: {f.official}")
        elif r.returncode == 0:
            print("✓ Driver instalado. Reinicia y ejecuta: codeforge setup --llama")
        return r.returncode
    admin = (["sudo"] if os.geteuid() != 0 else []) if dry_run else _admin_prefix()
    for p in plans:
        print(f"\n▶ {p.description}")
        for cmd in p.commands:
            if cmd[0].startswith("__"):
                _special(cmd, admin, dry_run)
                continue
            full = cmd if cmd[0] == "curl" else admin + cmd
            print("  $ " + " ".join(full))
            if not dry_run and subprocess.run(full).returncode != 0:
                print("  ✗ falló; no se continúa.")
                return 1
    if not dry_run:
        print("\n✓ Hecho. " + ("Reinicia el equipo y después ejecuta: codeforge setup --llama"
                               if any(p.reboot and p.commands for p in plans) else "Ejecuta: codeforge setup --llama"))
    return 0


def print_check(hw: Hardware | None = None) -> None:
    hw = hw or detect()
    icons = {"ok": "✓", "update": "↑", "missing": "✗", "none": "·"}
    for f in check(hw):
        print(f"{icons[f.status]} [{f.vendor}] {f.gpu}" + (f" — driver {f.current}" if f.current else ""))
        print(f"    {f.message}")
        if f.status in ("update", "missing") and f.official:
            print(f"    Fuente oficial: {f.official}")
    plans = plan(hw)
    if plans:
        print("\nPara instalar/actualizar automáticamente desde la fuente oficial:  codeforge drivers --install")
        print("(ver antes qué haría:  codeforge drivers --install --dry-run)")


if __name__ == "__main__":
    print(platform.platform())
    print_check()
    if "--install" in sys.argv:
        sys.exit(install(dry_run="--dry-run" in sys.argv))
