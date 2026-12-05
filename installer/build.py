"""Construye los instaladores de CodeForge en dist/.

  LLAMA_SRC=/ruta/llama.cpp python installer/build.py   (requiere `makensis` para el .exe de Windows)

El código fuente de llama.cpp (commit fijado en codeforge/provision.py) viaja en vendor/ dentro de cada
instalador: se compila en el equipo del usuario durante la instalación.

Genera:
  CodeForge-Installer-windows.exe     instalador NSIS (sin administrador, sin preguntas)
  CodeForge-Installer-windows.zip     el .exe dentro de un zip (por si el .exe suelto se bloquea)
  CodeForge-portable-windows.zip      lo mismo como carpeta portable (INSTALAR.cmd)
  llama-server-windows-x64.zip        solo el motor llama-server.exe con sus DLL
  CodeForge-Installer-linux-x64.run   autoextraíble (sh), PC con Intel/AMD
  CodeForge-Installer-linux-arm64.run autoextraíble (sh), ARM64 (Raspberry Pi 4/5, servidores ARM…)
  CodeForge-Installer-macos.command   autoextraíble (sh; doble clic abre Terminal)
  CodeForge-Installer-android.sh      autoextraíble para Termux
  CodeForge-Android-<versión>.apk     app autónoma (Python 3.12 + llama-server ARM64 dentro, sin Termux)
  CodeForge-source.zip                código fuente + documentación
  SHA256SUMS.txt
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
STAGE = ROOT / "build" / "payload"
INCLUDE = ["codeforge", "installer", "docs", "scripts", "tests", "config.yaml", "README.md", "CHANGELOG.md", "INSTALAR.md",
           "requirements.txt", "pyproject.toml", "install.sh", "install.ps1"]
EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache"}


def version() -> str:
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "codeforge" / "__init__.py").read_text())
    return m.group(1) if m else "0.0.0"


def stage() -> Path:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    for name in INCLUDE:
        src = ROOT / name
        if not src.exists():
            continue
        if src.is_dir():
            shutil.copytree(src, STAGE / name, ignore=shutil.ignore_patterns(*EXCLUDE_DIRS, "*.pyc"))
        else:
            shutil.copy2(src, STAGE / name)
    # PowerShell 5.1 necesita BOM para leer UTF-8; los .cmd van en CRLF
    for ps1 in STAGE.rglob("*.ps1"):
        text = ps1.read_text(encoding="utf-8-sig")
        ps1.write_text(text, encoding="utf-8-sig")
    llama_source(STAGE)
    (STAGE / "INSTALAR.cmd").write_bytes(
        b'@echo off\r\nrem Instala CodeForge en esta misma carpeta (portable). No pregunta nada.\r\n'
        b'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\\bootstrap.ps1" -Root "%~dp0."\r\n')
    return STAGE


# código de llama.cpp para compilar en el equipo: solo lo necesario para llama-server (CPU, CUDA, Vulkan, Metal)
LLAMA_KEEP = ["CMakeLists.txt", "LICENSE", "cmake/", "include/", "src/", "common/", "vendor/", "licenses/", "ggml/",
              "tools/", "scripts/ui-assets.cmake"]
LLAMA_DROP = ["tools/ui/", "tools/server/tests/", "tools/server/bench/"] + [
    f"ggml/src/ggml-{b}/" for b in ("cann", "sycl", "opencl", "hexagon", "openvino", "et", "webgpu", "virtgpu", "musa",
                                     "zdnn", "zendnn", "hip")]


LLAMA_UI = {f"tools/ui/{n}" for n in ("CMakeLists.txt", "ui.h.in", "ui.cpp.in", "sources.cmake")}  # sin la web de llama.cpp


def llama_source(dest: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from codeforge.provision import LLAMA_COMMIT, LLAMA_SRC_ARCHIVE

    src = Path(os.environ.get("LLAMA_SRC", ROOT.parent / "llama.cpp"))
    try:
        raw = subprocess.check_output(["git", "-C", str(src), "archive", "--format=tar", LLAMA_COMMIT])
    except (OSError, subprocess.CalledProcessError):
        have = ROOT / LLAMA_SRC_ARCHIVE  # el que ya viene en vendor/ (mismo commit)
        if have.exists():
            (dest / LLAMA_SRC_ARCHIVE).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(have, dest / LLAMA_SRC_ARCHIVE)
            print(f"  código de llama.cpp {LLAMA_COMMIT[:7]}: {have.stat().st_size / 1e6:.1f} MB (de vendor/)")
        else:
            print(f"⚠ sin llama.cpp {LLAMA_COMMIT[:7]} en {src} (LLAMA_SRC): el instalador lo descargará de GitHub")
        return
    out = dest / LLAMA_SRC_ARCHIVE
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(raw)) as tin, tarfile.open(out, "w:xz", preset=9) as tout:
        for m in tin.getmembers():
            n = m.name
            if n in LLAMA_UI or (any(n == k.rstrip("/") or n.startswith(k) for k in LLAMA_KEEP)
                                                  and not any(n.startswith(d) for d in LLAMA_DROP)):
                f = tin.extractfile(m) if m.isfile() else None
                m.name = f"llama.cpp/{n}"
                tout.addfile(m, f)
    print(f"  código de llama.cpp {LLAMA_COMMIT[:7]}: {out.stat().st_size / 1e6:.1f} MB")


# llama-server compilado (installer/build_llama.sh) que viaja con cada instalador
PREBUILT = ROOT / "prebuilt"
PLATFORM_PREBUILT = {"linux-x64": ["linux-x64"], "linux-arm64": ["linux-arm64"], "macos": ["macos-arm64", "macos-x64"], "android": ["android-arm64"],
                     "windows": ["windows-x64"]}


def add_prebuilt(dest: Path, platform: str) -> list[str]:
    """Copia a dest/prebuilt los binarios de esa plataforma. Devuelve los incluidos."""
    added = []
    for key in PLATFORM_PREBUILT[platform]:
        src = PREBUILT / key
        if (src / "llama-server").exists() or (src / "llama-server.exe").exists():
            shutil.copytree(src, dest / "prebuilt" / key, symlinks=True)
            added.append(key)
    return added


def tar_payload(src: Path, platform: str) -> tuple[bytes, list[str]]:
    work = src.parent / f"payload-{platform}"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work, symlinks=True, ignore=shutil.ignore_patterns("INSTALAR.cmd"))
    added = add_prebuilt(work, platform)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=9) as t:
        for p in sorted(work.rglob("*")):
            info = t.gettarinfo(str(p), arcname=p.relative_to(work).as_posix())
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if p.is_file() and not p.is_symlink():
                with open(p, "rb") as f:
                    t.addfile(info, f)
            else:
                t.addfile(info)
    return buf.getvalue(), added


def build_unix(src: Path) -> list[Path]:
    head = (ROOT / "installer" / "bootstrap.sh").read_bytes()
    assert head.rstrip().endswith(b"__CODEFORGE_PAYLOAD_BELOW__")
    head = head.rstrip() + b"\n"
    out = []
    for platform, name in (("linux-x64", "CodeForge-Installer-linux-x64.run"),
                           ("linux-arm64", "CodeForge-Installer-linux-arm64.run"), ("macos", "CodeForge-Installer-macos.command"),
                           ("android", "CodeForge-Installer-android.sh")):
        payload, added = tar_payload(src, platform)
        p = DIST / name
        p.write_bytes(head + payload)
        p.chmod(0o755)
        print(f"  {name}: llama-server incluido → {', '.join(added) or 'ninguno (se descarga el oficial)'}")
        out.append(p)
    return out


def build_windows(src: Path, ver: str) -> list[Path]:
    out = []
    win = src.parent / "stage-win"
    if win.exists():
        shutil.rmtree(win)
    shutil.copytree(src, win)
    added = add_prebuilt(win, "windows")
    print(f"  Windows: llama-server incluido → {', '.join(added) or 'ninguno (se descarga el oficial)'}")
    src = win
    zp = DIST / "CodeForge-portable-windows.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                z.write(p, f"CodeForge/{p.relative_to(src).as_posix()}")
    out.append(zp)
    makensis = shutil.which("makensis")
    if not makensis:
        print("⚠ makensis no está instalado: se omite el .exe (apt install nsis / choco install nsis)")
        return out
    exe = DIST / "CodeForge-Installer-windows.exe"
    payload_dir = src.parent / "payload-win"
    if payload_dir.exists():
        shutil.rmtree(payload_dir)
    shutil.copytree(src, payload_dir, ignore=shutil.ignore_patterns("INSTALAR.cmd"))
    subprocess.check_call([makensis, "-V2", f"-DPAYLOAD={payload_dir}", f"-DOUTFILE={exe}", f"-DVERSION={ver}",
                           str(ROOT / "installer" / "codeforge.nsi")])
    out.append(exe)
    # el .exe también dentro de un zip (algunos navegadores y apps de mensajería bloquean los .exe sueltos)
    zexe = DIST / "CodeForge-Installer-windows.zip"
    with zipfile.ZipFile(zexe, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(exe, exe.name)
        z.write(src / "INSTALAR.md", "INSTALAR.md")
    out.append(zexe)
    llama = src / "prebuilt" / "windows-x64"
    if (llama / "llama-server.exe").exists():
        zl = DIST / "llama-server-windows-x64.zip"
        with zipfile.ZipFile(zl, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in sorted(llama.rglob("*")):
                if p.is_file():
                    z.write(p, f"llama-server-windows-x64/{p.relative_to(llama).as_posix()}")
        out.append(zl)
    return out


def build_source(src: Path, ver: str) -> Path:
    zp = DIST / "CodeForge-source.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                z.write(p, f"codeforge-{ver}/{p.relative_to(src).as_posix()}")
    return zp


def main() -> None:
    ver = version()
    DIST.mkdir(exist_ok=True)
    for f in DIST.iterdir():
        f.unlink()
    src = stage()
    files = build_unix(src) + build_windows(src, ver) + [build_source(src, ver)]
    # APK autónoma (Python + llama-server dentro, sin Termux): se compila con installer/android-app/ y
    # se deja en prebuilt/android-app/. La APK lanzadora para Termux (installer/android/) queda solo como fuente.
    apk_src = PREBUILT / "android-app" / f"CodeForge-Android-{ver}.apk"
    if apk_src.exists():
        apk = DIST / apk_src.name
        shutil.copy2(apk_src, apk)
        files.append(apk)
    else:
        print(f"⚠ falta {apk_src}: compílala con installer/android-app/build_all.sh")
    sums = []
    for f in files:
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        sums.append(f"{h}  {f.name}")
        print(f"  {f.name:<38} {f.stat().st_size / 1e6:6.2f} MB")
    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n")
    print(f"✔ CodeForge {ver}: {len(files)} paquetes en {DIST}")


if __name__ == "__main__":
    sys.exit(main())
