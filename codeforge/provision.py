"""Aprovisionamiento automático y desatendido: llama.cpp + modelo + ajuste al hardware.

Todo queda dentro de la carpeta de CodeForge (portable):
  bin/      llama-server compilado aquí, portable, con la GPU del equipo (cuda | vulkan | metal | cpu)
  models/   modelo GGUF (+ proyector de visión)
  config.yaml ajustado (n_gpu_layers, n_ctx, hilos, rutas relativas)
  data/hardware.json  informe del hardware detectado

Cada paso es tolerante a fallos: si algo no se puede (sin red, sin GPU…), se elige la siguiente mejor
opción y se informa, nunca se pregunta.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from codeforge.hardware import Hardware, detect, recommend

UA = {"User-Agent": "CodeForge-installer"}


def hf_endpoint() -> str:
    """Hugging Face o un espejo suyo (variable estándar HF_ENDPOINT)."""
    return os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------- red
def http_get(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def download(url: str, dest: Path, sha256: str | None = None, size: int | None = None, progress=None) -> Path:
    """Descarga con reanudación y verificación SHA-256 (si se conoce). ``progress(hecho, total)`` opcional."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (size is None or dest.stat().st_size == size) and (not sha256 or _sha256(dest) == sha256):
        log(f"  ya descargado: {dest.name}")
        return dest
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = dict(UA)
    if have:
        headers["Range"] = f"bytes={have}-"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r:
                if have and r.status != 206:
                    have = 0
                total = int(r.headers.get("content-length") or 0) + have
                with open(part, "ab" if have else "wb") as f:
                    done, t0, last = have, time.time(), 0.0
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                        done += len(chunk)
                        if time.time() - last > 1.5:
                            last = time.time()
                            if progress:
                                progress(done, total)
                            pct = f"{100 * done / total:5.1f}%" if total else ""
                            speed = (done - have) / max(time.time() - t0, 1e-3) / 1e6
                            print(f"\r  {dest.name}: {done / 1e9:.2f} GB {pct} · {speed:.1f} MB/s   ", end="", flush=True)
            print()
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == 3:
                raise
            log(f"\n  reintentando ({e})…")
            time.sleep(3 * (attempt + 1))
            have = part.stat().st_size if part.exists() else 0
            headers["Range"] = f"bytes={have}-"
    if size and part.stat().st_size != size:
        raise RuntimeError(f"Tamaño incorrecto en {dest.name}: {part.stat().st_size} != {size}")
    if sha256:
        got = _sha256(part)
        if got != sha256.lower():
            part.unlink()
            raise RuntimeError(f"SHA-256 no coincide en {dest.name} (descarga corrupta o manipulada)")
        log("  ✓ SHA-256 verificado")
    part.replace(dest)
    return dest


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


def disk_free_mb(path: Path) -> int:
    return shutil.disk_usage(path).free // (1024 * 1024)


# ---------------------------------------------------------------- llama.cpp (compilado en este equipo, portable)
# El instalador lleva el código fuente de llama.cpp de este commit (vendor/, lo genera installer/build.py) y lo
# compila aquí sin -march=native: variantes de CPU elegidas al arrancar (SSE4.2 … AVX-512 / ARMv8.0 … ARMv9) +
# la GPU del equipo (CUDA, Vulkan o Metal) si hay su SDK. Si no se puede compilar, se usa el binario incluido.
LLAMA_COMMIT = "5c8854fd88319125125dc4b836c98b1b215b0f23"
LLAMA_SRC_ARCHIVE = "vendor/llama.cpp-src.tar.xz"
GH_REPO = "ggml-org/llama.cpp"


def _server_ok(exe: Path) -> bool:
    env = dict(os.environ, LD_LIBRARY_PATH=str(exe.parent), DYLD_LIBRARY_PATH=str(exe.parent))
    try:
        p = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60, env=env, cwd=exe.parent)
        return p.returncode == 0 or "version" in (p.stdout + p.stderr).lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


def _find(name: str, *dirs) -> str | None:
    for d in dirs:
        for n in (name, name + ".exe"):
            if d and (Path(d) / n).is_file():
                return str(Path(d) / n)
    return shutil.which(name)


def toolchain(hw: Hardware) -> dict:
    """cmake, ninja y compilador. Lo que se puede instalar sin administrador y sin preguntar se instala
    (cmake/ninja con pip dentro del Python de CodeForge; en Termux, clang y cmake con pkg)."""
    if hw.os == "android":
        if not (shutil.which("cmake") and shutil.which("clang++")) and shutil.which("pkg"):
            log("  pkg install clang cmake ninja (repositorio de Termux)")
            subprocess.run(["pkg", "install", "-y", "clang", "cmake", "ninja"], check=False,
                           env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
        if not (shutil.which("cmake") and shutil.which("clang++")):
            return {"error": "Termux sin clang/cmake"}
        return {"cmake": shutil.which("cmake"), "ninja": shutil.which("ninja"), "compiler": "clang",
                "cxx": shutil.which("clang++")}
    scripts = sysconfig.get_path("scripts")
    if not _find("cmake", scripts):
        log("  instalando cmake y ninja (PyPI, dentro de la carpeta de CodeForge)")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "cmake>=3.21", "ninja"], check=False)
    tc = {"cmake": _find("cmake", scripts), "ninja": _find("ninja", scripts)}
    if not tc["cmake"]:
        return {"error": "no se pudo instalar cmake"}
    if hw.os == "windows":
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / \
            "Microsoft Visual Studio/Installer/vswhere.exe"
        if vswhere.exists():
            p = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                               capture_output=True, text=True)
            if p.stdout.strip():
                return dict(tc, compiler="msvc", cxx="cl")
        if shutil.which("g++"):
            return dict(tc, compiler="gcc", cxx=shutil.which("g++"))
        return {"error": "sin compilador C++ (Visual Studio Build Tools o MinGW-w64)"}
    if hw.os == "macos" and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode != 0:
        return {"error": "sin Xcode Command Line Tools (xcode-select --install)"}  # no se lanza el diálogo
    cxx = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        return {"error": "sin compilador C++ (instala build-essential / gcc-c++)"}
    return dict(tc, compiler="clang" if "clang" in Path(cxx).name or hw.os == "macos" else "gcc", cxx=cxx)


def _gpu_flags(hw: Hardware, variant: str, tc: dict) -> tuple[list[str], str]:
    """Opciones de la GPU según el SDK presente. Si falta, baja a la siguiente variante (cuda → vulkan → cpu)."""
    if variant == "cuda":
        cuda = os.environ.get("CUDA_PATH") or os.environ.get("CUDA_HOME") or ""
        nvcc = _find("nvcc", cuda and Path(cuda) / "bin", "/usr/local/cuda/bin", "/opt/cuda/bin")
        if nvcc and (hw.os != "windows" or tc["compiler"] == "msvc"):
            return ["-DGGML_CUDA=ON", f"-DCMAKE_CUDA_COMPILER={nvcc}"], "cuda"
        log("  sin CUDA Toolkit (nvcc): no se puede compilar para CUDA")
        variant = "vulkan" if hw.vulkan else "cpu"
    if variant == "vulkan":
        sdk = os.environ.get("VULKAN_SDK") or ""
        prefix = os.environ.get("PREFIX", "/usr")
        glslc = _find("glslc", sdk and Path(sdk) / "bin")
        header = any(Path(p).exists() for p in (sdk and Path(sdk) / "Include/vulkan/vulkan.h",
                                                sdk and Path(sdk) / "include/vulkan/vulkan.h",
                                                "/usr/include/vulkan/vulkan.h", f"{prefix}/include/vulkan/vulkan.h") if p)
        if glslc and header:
            return ["-DGGML_VULKAN=ON"], "vulkan"
        log("  sin Vulkan SDK (glslc y cabeceras): no se puede compilar para Vulkan")
        variant = "cpu"
    if variant == "metal" and hw.os == "macos" and hw.arch == "arm64":
        return ["-DGGML_METAL=ON", "-DGGML_METAL_EMBED_LIBRARY=ON"], "metal"
    return (["-DGGML_METAL=OFF"] if hw.os == "macos" else []), "cpu"


def _llama_source(root: Path) -> Path:
    dest = root / "build" / f"llama.cpp-{LLAMA_COMMIT[:7]}"
    if (dest / "CMakeLists.txt").exists():
        return dest
    arc = root / LLAMA_SRC_ARCHIVE
    if arc.exists():
        data, mode = arc.read_bytes(), "r:xz"
    else:  # instalación desde el código fuente de CodeForge: el mismo commit fijado, de GitHub
        log(f"  descargando el código de llama.cpp {LLAMA_COMMIT[:7]}")
        data, mode = http_get(f"https://codeload.github.com/{GH_REPO}/tar.gz/{LLAMA_COMMIT}", timeout=600), "r:gz"
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as t:
        try:
            t.extractall(tmp, filter="data")
        except TypeError:  # Python < 3.10.12 sin filtros de extracción
            t.extractall(tmp)
    next(tmp.iterdir()).rename(dest)
    shutil.rmtree(tmp, ignore_errors=True)
    return dest


def _run_logged(cmd: list[str], logfile: Path, cwd: Path, env: dict) -> None:
    """Ejecuta mostrando el progreso cada ~15 s; la salida completa va a logfile."""
    with open(logfile, "a", encoding="utf-8") as lf:
        lf.write("$ " + " ".join(cmd) + "\n")
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             errors="replace")
        last, tail = 0.0, []
        for line in p.stdout:
            lf.write(line)
            tail = (tail + [line.rstrip()])[-15:]
            m = re.match(r"\s*\[\s*(\d+)/(\d+)\]|\s*\[\s*(\d+)%\]", line)
            if m and time.time() - last > 15:
                last = time.time()
                pct = int(m[3]) if m[3] else 100 * int(m[1]) // int(m[2])
                log(f"    compilando… {pct}%")
        if p.wait() != 0:
            raise RuntimeError(f"falló `{Path(cmd[0]).name} {cmd[1]}` (registro: {logfile})\n" + "\n".join(tail))


def _bundle_runtime(out: Path, hw: Hardware, tc: dict, variant: str) -> None:
    """Copia junto al binario las bibliotecas de ejecución que no trae el sistema (carpeta portable)."""
    libs: list[Path] = []
    if hw.os == "windows":
        if tc["compiler"] == "gcc":
            gdir = Path(tc["cxx"]).parent
            libs += [gdir / n for n in ("libstdc++-6.dll", "libgcc_s_seh-1.dll", "libwinpthread-1.dll", "libgomp-1.dll")]
        if variant == "cuda" and os.environ.get("CUDA_PATH"):
            for pat in ("cudart64_*.dll", "cublas64_*.dll", "cublasLt64_*.dll"):
                libs += Path(os.environ["CUDA_PATH"], "bin").rglob(pat)
    elif hw.os == "linux" and variant == "cuda":
        for so in out.glob("libggml-cuda*.so*"):
            p = subprocess.run(["ldd", str(so)], capture_output=True, text=True)
            for m in re.finditer(r"(libcu(?:dart|blas|blasLt)\.so[.\d]*) => (\S+)", p.stdout):
                libs.append(Path(m[2]))
    for lib in libs:
        if lib.is_file() and not (out / lib.name).exists():
            shutil.copy2(lib, out / lib.name)


def build_from_source(root: Path, hw: Hardware, variant: str, cpu_ok: bool = True) -> dict:
    """Compila llama-server en este equipo, portable, en <root>/bin."""
    tc = toolchain(hw)
    if "error" in tc:
        raise RuntimeError(tc["error"])
    gpu, real = _gpu_flags(hw, variant, tc)
    if real == "cpu" and variant != "cpu" and not cpu_ok:
        raise RuntimeError("no hay SDK de GPU para compilar; el binario incluido ya aprovecha la GPU con Vulkan")
    src = _llama_source(root)
    bdir = src / "build-cf"
    logfile = root / "data" / "llama-build.log"
    logfile.parent.mkdir(exist_ok=True)
    logfile.write_text(f"llama.cpp {LLAMA_COMMIT} · variante {real} · {tc}\n", encoding="utf-8")
    base = ["-DCMAKE_BUILD_TYPE=Release", "-DGGML_NATIVE=OFF", "-DLLAMA_CURL=OFF", "-DLLAMA_OPENSSL=OFF",
            "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF", "-DLLAMA_BUILD_APP=OFF", "-DLLAMA_BUILD_UI=OFF",
            "-DLLAMA_USE_PREBUILT_UI=OFF"] + gpu
    if tc.get("ninja") and tc["compiler"] != "msvc":
        base += ["-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={tc['ninja']}"]
    elif hw.os == "windows" and tc["compiler"] == "gcc":
        base += ["-G", "MinGW Makefiles"]
    if hw.os == "macos":
        attempts = [["-DBUILD_SHARED_LIBS=OFF", "-DCMAKE_OSX_DEPLOYMENT_TARGET=11.0"]]
    else:
        rpath = [] if hw.os == "windows" else ["-DCMAKE_INSTALL_RPATH=$ORIGIN", "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON"]
        attempts = [["-DBUILD_SHARED_LIBS=ON", "-DGGML_BACKEND_DL=ON", "-DGGML_CPU_ALL_VARIANTS=ON"] + rpath,
                    ["-DBUILD_SHARED_LIBS=OFF"]]  # respaldo: CPU genérica (sin variantes) si el compilador no las admite
    env = dict(os.environ, CMAKE_BUILD_PARALLEL_LEVEL=str(os.cpu_count() or 2))
    t0, err = time.time(), None
    for i, extra in enumerate(attempts):
        shutil.rmtree(bdir, ignore_errors=True)
        try:
            log(f"  configurando ({real}{', variantes de CPU' if 'GGML_CPU_ALL_VARIANTS' in str(extra) else ''})")
            _run_logged([tc["cmake"], "-S", str(src), "-B", str(bdir)] + base + extra, logfile, src, env)
            _run_logged([tc["cmake"], "--build", str(bdir), "--config", "Release", "-j", str(os.cpu_count() or 2),
                         "--target", "llama-server"], logfile, src, env)
            err = None
            break
        except RuntimeError as e:
            err = e
            if i + 1 < len(attempts):
                log("  la compilación con variantes de CPU falló; se reintenta con CPU genérica")
    if err:
        raise err
    out = root / "bin"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    for f in (bdir / "bin").rglob("*"):
        if (f.is_file() or f.is_symlink()) and (f.name.startswith("llama-server") or f.suffix in (".dll", ".dylib")
                                                or ".so" in f.name) and f.suffix not in (".pdb", ".lib", ".exp"):
            shutil.copy2(f, out / f.name, follow_symlinks=False)
    _bundle_runtime(out, hw, tc, real)
    (out / "licenses").mkdir()
    shutil.copy2(src / "LICENSE", out / "licenses" / "LICENSE-llama.cpp.txt")
    for lic in (src / "licenses").glob("*"):
        shutil.copy2(lic, out / "licenses" / f"{lic.name}.txt")
    (out / "BUILD_INFO.txt").write_text(f"llama.cpp {LLAMA_COMMIT[:7]}\ncompilado en este equipo "
                                        f"{time.strftime('%Y-%m-%d %H:%M')}\nvariante {real}\n", encoding="utf-8")
    exe = out / ("llama-server.exe" if hw.os == "windows" else "llama-server")
    if not _server_ok(exe):
        raise RuntimeError(f"el llama-server compilado no arranca (registro: {logfile})")
    shutil.rmtree(src, ignore_errors=True)  # libera ~1 GB de objetos intermedios
    log(f"  compilado en {(time.time() - t0) / 60:.0f} min")
    return {"server_bin": f"bin/{exe.name}", "variant": real,
            "source": f"compilado aquí (llama.cpp {LLAMA_COMMIT[:7]}, portable)"}


# Binarios compilados que viajan con el instalador (installer/build_llama.sh): qué variantes cubre cada uno.
BUNDLED = {"linux-x64": {"cpu", "vulkan"}, "windows-x64": {"cpu"}, "linux-arm64": {"cpu"}, "android-arm64": {"cpu"},
           "macos-arm64": {"cpu"}, "macos-x64": {"cpu"}}


def bundled_dir(root: Path, hw: Hardware) -> tuple[Path | None, set[str]]:
    key = f"{hw.os}-{'x64' if hw.arch == 'x86_64' else hw.arch}"
    d = root / "prebuilt" / key
    exe = d / ("llama-server.exe" if hw.os == "windows" else "llama-server")
    if not exe.is_file():
        return None, set()
    caps = set(BUNDLED.get(key, {"cpu"}))
    if "vulkan" in caps and not any(d.glob("*ggml-vulkan*")):
        caps.discard("vulkan")
    return d, caps


def _use_bundled(root: Path, hw: Hardware, d: Path, caps: set[str]) -> dict | None:
    bindir = root / "bin"
    exe_name = "llama-server.exe" if hw.os == "windows" else "llama-server"
    if bindir.exists():
        shutil.rmtree(bindir)
    shutil.copytree(d, bindir, symlinks=True)
    exe = bindir / exe_name
    if os.name != "nt":
        for f in bindir.iterdir():
            if f.is_file() and not f.is_symlink():
                f.chmod(f.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    if not _server_ok(exe):
        shutil.rmtree(bindir, ignore_errors=True)
        return None
    info = (d / "BUILD_INFO.txt").read_text().splitlines()[0] if (d / "BUILD_INFO.txt").exists() else ""
    real = "vulkan" if ("vulkan" in caps and hw.vulkan and hw.best_gpu) else "cpu"
    return {"server_bin": f"bin/{exe_name}", "variant": real, "source": f"incluido ({d.name}, {info})"}


def install_llama(root: Path, hw: Hardware, rec: dict, local_bin: str | None = None, variant: str | None = None) -> dict:
    """Instala llama-server en <root>/bin. Devuelve {"server_bin", "variant", "source"}.

    Orden: 1) compilarlo aquí (portable, con la GPU si hay SDK) · 2) el binario incluido en el instalador ·
    3) en Termux, su paquete llama-cpp · 4) un llama-server que ya esté en el PATH."""
    variant = variant or rec["llama_variant"]
    bindir = root / "bin"
    exe_name = "llama-server.exe" if hw.os == "windows" else "llama-server"
    if local_bin:  # instalación offline: binarios ya compilados/descargados
        src = Path(local_bin)
        src = src if src.is_dir() else src.parent
        if bindir.exists():
            shutil.rmtree(bindir)
        shutil.copytree(src, bindir, symlinks=False)
        exe = bindir / exe_name
        if not _server_ok(exe):
            raise RuntimeError(f"{exe} no funciona")
        return {"server_bin": f"bin/{exe_name}", "variant": variant, "source": f"local:{local_bin}"}
    bdir, bcaps = bundled_dir(root, hw)
    bundled_gpu = bool(bdir and "vulkan" in bcaps and hw.vulkan and hw.best_gpu)
    errors = []
    log(f"  compilando llama.cpp {LLAMA_COMMIT[:7]} en este equipo (portable, {variant}); tarda unos minutos")
    try:
        return build_from_source(root, hw, variant, cpu_ok=not (variant != "cpu" and bundled_gpu))
    except Exception as e:  # noqa: BLE001
        errors.append(f"compilación: {str(e).splitlines()[0]}")
        log(f"  ✗ no se compila: {str(e).splitlines()[0]}")
    if bdir and (r := _use_bundled(root, hw, bdir, bcaps)):
        log(f"  se usa el llama-server incluido en el instalador ({r['variant']})")
        return r
    if hw.os == "android" and shutil.which("pkg"):
        subprocess.run(["pkg", "install", "-y", "llama-cpp"], check=False,
                       env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
    if shutil.which("llama-server"):
        return {"server_bin": shutil.which("llama-server"), "variant": "cpu", "source": "PATH"}
    raise RuntimeError("No se pudo instalar llama.cpp: " + " | ".join(errors))


# ---------------------------------------------------------------- modelo
QUANT_FALLBACK = ["Q4_K_M", "Q4_K_S", "Q5_K_M", "Q4_0", "Q8_0", "Q6_K", "IQ4_XS"]


def _hf_files(repo: str) -> list[dict]:
    info = json.loads(http_get(f"{hf_endpoint()}/api/models/{repo}?blobs=true", timeout=60))
    out = []
    for s in info.get("siblings", []):
        if s["rfilename"].endswith(".gguf"):
            out.append({"name": s["rfilename"], "size": s.get("size"),
                        "sha256": (s.get("lfs") or {}).get("sha256")})
    return out


def choose_files(files: list[dict], quant: str) -> tuple[dict | None, dict | None]:
    mm = [f for f in files if "mmproj" in f["name"].lower()]
    weights = [f for f in files if f not in mm and "-of-0" not in f["name"]]
    w = None
    for q in [quant] + [x for x in QUANT_FALLBACK if x != quant]:
        hits = [f for f in weights if q.lower() in f["name"].lower()]
        if hits:
            w = min(hits, key=lambda f: len(f["name"]))
            break
    mm.sort(key=lambda f: (0 if "f16" in f["name"].lower() else 1 if "q8" in f["name"].lower() else 2))
    return w, (mm[0] if mm else None)


def install_model(root: Path, rec: dict, model_file: str | None = None, mmproj_file: str | None = None,
                  repo: str | None = None, quant: str | None = None) -> dict:
    models = root / "models"
    models.mkdir(exist_ok=True)

    def place(src: str) -> str:
        p = Path(src).expanduser().resolve()
        try:
            return p.relative_to(root).as_posix()
        except ValueError:
            dest = models / p.name
            if not dest.exists():
                log(f"  copiando {p.name} a models/")
                shutil.copy2(p, dest)
            return dest.relative_to(root).as_posix()

    if model_file:
        return {"model_path": place(model_file), "mmproj_path": place(mmproj_file) if mmproj_file else "",
                "source": "local"}
    errors = []
    for r in ([repo] if repo else rec["model_repos"]):
        try:
            w, mm = choose_files(_hf_files(r), quant or rec["quant"])
            if not w:
                errors.append(f"{r}: sin fichero GGUF adecuado")
                continue
            need = ((w.get("size") or 0) + ((mm or {}).get("size") or 0)) // (1024 * 1024) + 500
            if disk_free_mb(root) < need:
                raise RuntimeError(f"espacio insuficiente: hacen falta ~{need} MB")
            log(f"  modelo {r} · {w['name']}")
            base = f"{hf_endpoint()}/{r}/resolve/main/"
            download(base + w["name"], models / Path(w["name"]).name, w.get("sha256"), w.get("size"))
            out = {"model_path": f"models/{Path(w['name']).name}", "mmproj_path": "", "source": r}
            if mm and rec.get("vision", True):
                download(base + mm["name"], models / Path(mm["name"]).name, mm.get("sha256"), mm.get("size"))
                out["mmproj_path"] = f"models/{Path(mm['name']).name}"
            return out
        except Exception as e:  # noqa: BLE001
            errors.append(f"{r}: {e}")
    raise RuntimeError("No se pudo descargar ningún modelo: " + " | ".join(errors))


# ---------------------------------------------------------------- configuración
def tune_config(root: Path, values: dict) -> None:
    """Escribe valores en config.yaml conservando comentarios (o lo crea)."""
    from codeforge.webui.server import set_yaml_values

    cfg = root / "config.yaml"
    text = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
    cfg.write_text(set_yaml_values(text, values), encoding="utf-8")


def self_test(root: Path, timeout: int = 300) -> tuple[bool, str]:
    """Arranca llama-server con la configuración final y pide una respuesta JSON corta."""
    from codeforge.config import Config
    from codeforge.llm import ServerLLM

    cfg = Config.load(root / "config.yaml")
    srv = ServerLLM(dict(cfg["llm"], server_url="http://127.0.0.1:18080"), cfg.home)
    try:
        srv.ensure_running(wait=timeout)
        out = srv.chat_json([{"role": "user", "content": 'Responde con {"ok": true}'}],
                            schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]})
        return True, f"llama-server responde (JSON: {out})"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[-800:]
    finally:
        srv.close()


def setup(root: Path, *, llama: bool = True, model: bool = True, local_bin: str | None = None,
          model_file: str | None = None, mmproj_file: str | None = None, repo: str | None = None,
          quant: str | None = None, variant: str | None = None, test: bool = True) -> dict:
    root = Path(root).resolve()
    hw = detect()
    rec = recommend(hw)
    if variant:
        rec["llama_variant"] = variant
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "hardware.json").write_text(json.dumps({"hardware": hw.to_dict(), "recommendation": rec},
                                                            indent=1, ensure_ascii=False), encoding="utf-8")
    result: dict = {"hardware": hw, "recommendation": rec, "warnings": []}
    values = {"llm.n_gpu_layers": rec["n_gpu_layers"], "llm.n_ctx": rec["n_ctx"], "llm.threads": rec["threads"],
              "llm.backend": "freellmapi"}  # FreeLLMAPI predeterminado; llama.cpp local de respaldo
    if rec.get("extra_args"):
        values["llm.extra_args"] = rec["extra_args"]
    if llama:
        log("▶ llama.cpp")
        try:
            r = install_llama(root, hw, rec, local_bin, variant)
            result["llama"] = r
            values["llm.server_bin"] = r["server_bin"]
            if r["variant"] == "cpu":
                values["llm.n_gpu_layers"] = 0
            log(f"  ✓ llama-server ({r['variant']}) desde {r['source']}")
        except Exception as e:  # noqa: BLE001
            result["warnings"].append(str(e))
            log(f"  ✗ {e}")
    if model:
        log("▶ modelo")
        try:
            m = install_model(root, rec, model_file, mmproj_file, repo, quant)
            result["model"] = m
            values["llm.model_path"] = m["model_path"]
            values["llm.mmproj_path"] = m["mmproj_path"]
            log(f"  ✓ {m['model_path']}" + (f" + {m['mmproj_path']}" if m["mmproj_path"] else ""))
        except Exception as e:  # noqa: BLE001
            result["warnings"].append(str(e))
            log(f"  ✗ {e}")
    tune_config(root, values)
    if test and result.get("model") and (result.get("llama") or not llama):
        log("▶ prueba de arranque del modelo")
        ok, msg = self_test(root)
        result["self_test"] = (ok, msg)
        log(("  ✓ " if ok else "  ✗ ") + msg)
        if not ok:
            result["warnings"].append("prueba del modelo: " + msg)
    return result


if __name__ == "__main__":
    print(setup(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
