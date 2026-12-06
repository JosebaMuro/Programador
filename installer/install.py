"""Instalador desatendido y portable de CodeForge (solo biblioteca estándar).

Lo lanzan los instaladores de cada plataforma (.exe, .run, .command, Android) después de dejar un
Python portable en <carpeta>/python. No pregunta nada: detecta el hardware y elige lo mejor.

  python installer/install.py --root DIR [--payload DIR] [opciones]

Todo queda dentro de DIR (Python, dependencias, llama.cpp, modelo, datos): la carpeta se puede mover o
copiar a otro equipo del mismo sistema operativo. No modifica el sistema (sin servicios, sin registro,
sin PATH); los drivers se gestionan aparte con `codeforge drivers --install`.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

KEEP = {"config.yaml", "data", "workspace", "models", "bin", "python", ".venv", "build", "INSTALL_REPORT.txt"}
CORE = ["requests>=2.31", "PyYAML>=6.0"]
COMMON = ["psutil>=5.9", "pillow>=10.0", "beautifulsoup4>=4.12", "pytest>=8.0"]
DESKTOP = ["mss>=9.0", "pyautogui>=0.9.54", "pyperclip>=1.8", "playwright>=1.44"]

# En Windows NO puede llamarse «CodeForge.cmd»: el sistema de archivos no distingue mayúsculas y
# sobrescribiría codeforge.cmd, que acabaría llamándose a sí mismo en bucle.
WEB_LAUNCHER = "Iniciar CodeForge.cmd" if os.name == "nt" else ("CodeForge.command" if sys.platform == "darwin" else "CodeForge-WebUI.sh")
CLI_LAUNCHER = "codeforge.cmd" if os.name == "nt" else "codeforge.sh"
T0 = time.time()
REPORT: list[str] = []
WARN: list[str] = []


def say(msg: str) -> None:
    line = f"[{time.time() - T0:6.1f}s] {msg}"
    print(line, flush=True)
    REPORT.append(line)


def is_android() -> bool:
    return "com.termux" in os.environ.get("PREFIX", "")


def run(cmd: list[str], **kw) -> int:
    say("  $ " + " ".join(str(c) for c in cmd))
    return subprocess.run(cmd, **kw).returncode


# ---------------------------------------------------------------- pasos
def sync_payload(payload: Path, root: Path) -> None:
    """Copia el programa a la carpeta de instalación conservando config.yaml y los datos del usuario."""
    if payload.resolve() == root.resolve():
        return
    for item in payload.iterdir():
        dest = root / item.name
        if item.name == "config.yaml" and dest.exists():
            shutil.copy2(item, root / "config.yaml.nuevo")  # se conserva la configuración del usuario
            continue
        if item.name in KEEP and dest.exists():
            continue
        if dest.exists():
            shutil.rmtree(dest) if dest.is_dir() and not dest.is_symlink() else dest.unlink()
        shutil.copytree(item, dest) if item.is_dir() else shutil.copy2(item, dest)
    shutil.rmtree(payload, ignore_errors=True)


def ensure_python(root: Path) -> str:
    """Devuelve el intérprete que usará CodeForge. Si no es el portable y no admite pip
    (p. ej. Python del sistema con PEP 668), crea <root>/.venv."""
    exe = sys.executable
    try:
        Path(exe).resolve().relative_to(root.resolve())
        return exe  # Python portable dentro de la carpeta
    except ValueError:
        pass
    if is_android():
        return exe
    venv = root / ".venv"
    vpy = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not vpy.exists():
        say("  Sin Python portable: se crea un entorno propio en .venv")
        if run([exe, "-m", "venv", str(venv)]) != 0:
            raise SystemExit("No se pudo crear el entorno Python (instala el paquete python3-venv) ")
    WARN.append("Se usa el Python del sistema (.venv): la carpeta no es 100 % portable entre equipos.")
    return str(vpy)


def pip_install(py: str, wheels: str | None, browser: bool) -> None:
    base = [py, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "-q"]
    if wheels:
        base += ["--no-index", "--find-links", wheels]
    run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"] + (["--no-index", "--find-links", wheels] if wheels else []))
    if run(base + CORE) != 0:
        raise SystemExit("No se pudieron instalar las dependencias básicas (¿sin conexión?)")
    extras = list(COMMON)
    if is_android():
        # en Termux estos paquetes se instalan precompilados con pkg
        subprocess.run(["pkg", "install", "-y", "python-pillow", "python-psutil"], capture_output=True)
        extras = ["beautifulsoup4>=4.12", "pytest>=8.0"]
    else:
        extras += DESKTOP if browser else DESKTOP[:-1]
    if run(base + extras) != 0:  # opcionales: si el lote falla, se reintenta uno a uno
        for pkg in extras:
            if run(base + [pkg]) != 0:
                WARN.append(f"No se pudo instalar {pkg}: la función que lo usa no estará disponible.")


def install_browser(py: str, root: Path) -> None:
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(root / "data" / "browsers"))
    if run([py, "-m", "playwright", "install", "chromium"], env=env) != 0:
        WARN.append("No se instaló Chromium: la herramienta 'browser' no estará disponible "
                    "(reintenta con: codeforge setup --browser).")


def write_launchers(root: Path, py: str) -> None:
    rel_py = None
    try:
        rel_py = Path(py).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        pass
    if os.name == "nt":
        pyexpr = f"%ROOT%{rel_py.replace('/', chr(92))}" if rel_py else py
        # newline="": las líneas ya llevan \r\n; sin esto Windows escribiría \r\r\n.
        (root / "codeforge.cmd").write_text(
            "@echo off\r\nsetlocal\r\nset \"ROOT=%~dp0\"\r\n"
            f"set \"PY={pyexpr}\"\r\n"
            "if not exist \"%PY%\" set \"PY=python\"\r\n"
            "set \"PLAYWRIGHT_BROWSERS_PATH=%ROOT%data\\browsers\"\r\n"
            "set \"PYTHONPATH=%ROOT%;%PYTHONPATH%\"\r\n"
            "set \"PYTHONUTF8=1\"\r\n"
            # Sin argumentos (doble clic o accesos antiguos a «CodeForge.cmd») abre la interfaz web.
            # Con goto y no con un bloque ( ): una ruta con «)» (p. ej. «Program Files (x86)») lo rompería.
            "if \"%~1\"==\"\" goto webui\r\n"
            "\"%PY%\" -m codeforge --config \"%ROOT%config.yaml\" %*\r\n"
            "exit /b\r\n"
            ":webui\r\n"
            "title CodeForge\r\n"
            "echo Iniciando CodeForge en http://127.0.0.1:7860 ...\r\n"
            "\"%PY%\" -m codeforge --config \"%ROOT%config.yaml\" webui --open\r\n", encoding="utf-8", newline="")
        (root / WEB_LAUNCHER).write_text(
            "@echo off\r\ncall \"%~dp0codeforge.cmd\"\r\n", encoding="utf-8", newline="")
        return
    pyexpr = f'"$ROOT/{rel_py}"' if rel_py else f'"{py}"'
    sh = (
        "#!/bin/sh\n# Lanzador portable de CodeForge: funciona aunque muevas la carpeta.\n"
        'ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"\n'
        f"PY={pyexpr}\n"
        '[ -x "$PY" ] || PY="$(command -v python3)"\n'
        'export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$ROOT/data/browsers}"\n'
        'export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"\n'
        'exec "$PY" -m codeforge --config "$ROOT/config.yaml" "$@"\n')
    web = ('#!/bin/sh\nROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"\n'
           'echo "Iniciando CodeForge en http://127.0.0.1:7860 …"\nexec "$ROOT/codeforge.sh" webui --open\n')
    for name, text in (("codeforge.sh", sh), (WEB_LAUNCHER, web)):
        p = root / name
        p.write_text(text, encoding="utf-8")
        p.chmod(0o755)
    if is_android():  # acceso directo para el widget de Termux (si está instalado Termux:Widget)
        shortcuts = Path.home() / ".shortcuts"
        try:
            shortcuts.mkdir(exist_ok=True)
            (shortcuts / "CodeForge").write_text(f'#!/data/data/com.termux/files/usr/bin/sh\nexec "{root}/codeforge.sh" webui --open\n')
            (shortcuts / "CodeForge").chmod(0o755)
        except OSError:
            pass


def codeforge(py: str, root: Path, *args: str, check: bool = False) -> int:
    env = dict(os.environ, PYTHONPATH=str(root), PLAYWRIGHT_BROWSERS_PATH=str(root / "data" / "browsers"),
               PYTHONUTF8="1")
    rc = run([py, "-m", "codeforge", "--config", str(root / "config.yaml"), *args], env=env, cwd=root)
    if check and rc != 0:
        raise SystemExit(f"Falló: codeforge {' '.join(args)}")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description="Instalador desatendido de CodeForge")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--payload", help="carpeta con el programa recién extraído (se sincroniza en --root)")
    ap.add_argument("--model-file", help="usar un modelo .gguf local (instalación sin conexión)")
    ap.add_argument("--mmproj-file")
    ap.add_argument("--llama-bin", help="carpeta con llama-server ya compilado/descargado")
    ap.add_argument("--repo", help="repositorio GGUF de Hugging Face a usar")
    ap.add_argument("--quant")
    ap.add_argument("--variant", choices=["cuda", "vulkan", "metal", "cpu"])
    ap.add_argument("--wheels", help="carpeta de wheels para instalar dependencias sin conexión")
    ap.add_argument("--skip-model", action="store_true")
    ap.add_argument("--skip-llama", action="store_true")
    ap.add_argument("--no-browser", action="store_true", help="no instalar Chromium para la herramienta browser")
    a = ap.parse_args()

    root = Path(a.root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    say(f"CodeForge · instalación desatendida en {root}")
    say(f"Sistema: {platform.platform()} · Python {platform.python_version()} ({sys.executable})")
    if sys.version_info < (3, 10):
        raise SystemExit("Se necesita Python 3.10 o superior")
    if a.payload:
        say("▶ Copiando el programa")
        sync_payload(Path(a.payload), root)
    for d in ("data", "workspace", "models"):
        (root / d).mkdir(exist_ok=True)

    say("▶ Python y dependencias")
    py = ensure_python(root)
    pip_install(py, a.wheels, browser=not a.no_browser and not is_android())
    write_launchers(root, py)

    say("▶ Hardware")
    codeforge(py, root, "hardware")

    say("▶ llama.cpp y modelo (elegidos según el hardware)")
    args = []
    if a.skip_llama:
        args.append("--model")
    if a.skip_model:
        args.append("--llama")
    if not (a.skip_llama and a.skip_model):
        for flag, val in (("--model-file", a.model_file), ("--mmproj-file", a.mmproj_file), ("--llama-bin", a.llama_bin),
                          ("--repo", a.repo), ("--quant", a.quant), ("--variant", a.variant)):
            if val:
                args += [flag, val]
        if codeforge(py, root, "setup", *args) != 0:
            WARN.append("El modelo o llama.cpp no quedaron listos: revisa el informe y ejecuta `codeforge setup`.")

    if not a.no_browser and not is_android():
        say("▶ Navegador para la herramienta web")
        install_browser(py, root)

    say("▶ Contenedor PyBox")
    codeforge(py, root, "sandbox", "status")
    if codeforge(py, root, "sandbox", "setup") != 0:
        WARN.append("El entorno Python del contenedor no se completó (se reintentará al primer uso).")

    say("▶ Drivers de GPU (solo comprobación; no se modifica el sistema)")
    codeforge(py, root, "drivers")

    say("▶ Diagnóstico final")
    codeforge(py, root, "doctor")

    lines = ["", "═" * 64, "✔ CodeForge instalado en " + str(root),
             f"  Interfaz web : {root / WEB_LAUNCHER}",
             f"  Terminal     : {root / CLI_LAUNCHER} run \"tu tarea\"",
             "  Drivers      : codeforge drivers --install   (opcional, mejora el rendimiento)"]
    if WARN:
        lines += ["", "Avisos:"] + [f"  ⚠ {w}" for w in WARN]
    lines.append("═" * 64)
    for line in lines:
        say(line)
    (root / "INSTALL_REPORT.txt").write_text("\n".join(REPORT) + "\n", encoding="utf-8")
    (root / "data" / "install.json").write_text(json.dumps({"date": time.strftime("%Y-%m-%d %H:%M:%S"),
                                                            "python": py, "warnings": WARN}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
