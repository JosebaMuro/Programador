"""Sandbox de CodeForge: PyBox, un contenedor propio escrito en Python (sin Docker).

Backends (``sandbox.mode: auto`` elige el mejor disponible):

  pybox-linux    namespaces de usuario/pid/montaje/red/uts/ipc + pivot_root a una raíz
                 de solo lectura + seccomp-BPF + rlimits (y cgroups vía systemd si existe).
                 Fuera del workspace no existe nada de tu disco. Sin red por defecto.
  pybox-macos    sandbox-exec (Seatbelt): escritura solo en el workspace, lectura de $HOME
                 denegada, red denegada, rlimits.
  pybox-windows  Job Object: límites de memoria/procesos/CPU, muerte en cascada,
                 restricciones de interfaz; red cortada por proxy. (Para aislamiento de
                 ficheros en Windows, ejecuta CodeForge dentro de WSL.)
  local          subproceso con rlimits (respaldo si nada de lo anterior está disponible).

Cada workspace tiene su propio entorno Python del contenedor en ``<workspace>/.venv``
(creado dentro del propio contenedor, con pytest); ``install_package`` instala ahí.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent / "pybox"
ETC_ENTRIES = ["passwd", "group", "hosts", "hostname", "resolv.conf", "nsswitch.conf", "host.conf", "gai.conf",
               "protocols", "services", "ssl", "ca-certificates", "ca-certificates.conf", "pki", "crypto-policies",
               "ld.so.cache", "ld.so.conf", "ld.so.conf.d", "localtime", "timezone", "alternatives", "mime.types",
               "os-release", "lsb-release", "debian_version", "python3*", "pip.conf", "gitconfig", "java*",
               "fonts", "bash.bashrc", "profile", "inputrc", "terminfo", "magic"]
CERT_VARS = ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "PIP_CERT", "NODE_EXTRA_CA_CERTS")
PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy", "ALL_PROXY", "all_proxy")
DEAD_PROXY = {k: "http://127.0.0.1:9" for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                                                "ALL_PROXY", "all_proxy")}
FEATURES = {
    "pybox-linux": ["namespaces user/pid/mount/net/uts/ipc/cgroup", "raíz propia de solo lectura (pivot_root)",
                    "solo el workspace es escribible", "sin red por defecto", "seccomp-BPF", "no_new_privs", "rlimits"],
    "pybox-macos": ["Seatbelt (sandbox-exec)", "escritura solo en workspace y temporales", "lectura de $HOME denegada",
                    "sin red por defecto", "rlimits"],
    "pybox-windows": ["Job Object (memoria, procesos, CPU)", "cierre en cascada", "restricciones de interfaz",
                      "red cortada por proxy", "sin aislamiento de ficheros (usa WSL para ello)"],
    "local": ["subproceso con rlimits", "sin aislamiento de ficheros ni de red"],
}


def base_python() -> str:
    exe = getattr(sys, "_base_executable", None) or sys.executable
    return os.path.realpath(exe)


def _rlimits(cpu: int, mem_mb: int, file_mb: int = 0):  # pragma: no cover - solo POSIX
    def apply():
        import resource

        if cpu:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
        for res, mb in ((resource.RLIMIT_AS, mem_mb), (resource.RLIMIT_FSIZE, file_mb)):
            if mb:
                try:
                    resource.setrlimit(res, (mb * 1024 * 1024,) * 2)
                except (ValueError, OSError):
                    pass
    return apply


def _count_user_procs(uid: int) -> int:
    n = 0
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                if os.stat(f"/proc/{d}").st_uid == uid:
                    n += 1
            except OSError:
                pass
    return n


def _exec(argv, *, shell=False, timeout=180, capture=True, **kw) -> tuple[int, str, str]:
    """Ejecuta con su propio grupo de procesos y lo mata entero si vence el tiempo."""
    if os.name == "posix" and capture:
        kw.setdefault("start_new_session", True)
    out = subprocess.PIPE if capture else None
    p = subprocess.Popen(argv, shell=shell, stdout=out, stderr=out, stdin=subprocess.DEVNULL if capture else None,
                         text=True, encoding="utf-8", errors="replace", **kw)
    try:
        so, se = p.communicate(timeout=timeout)
        return p.returncode, so or "", se or ""
    except subprocess.TimeoutExpired:
        try:
            if os.name == "posix":
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
        except OSError:
            pass
        so, se = p.communicate()
        return -9, so or "", (se or "") + f"\nTIMEOUT tras {timeout}s (procesos del contenedor eliminados)"


class Sandbox:
    def __init__(self, cfg: dict, workspace: Path, state_dir: Path | None = None):
        self.cfg = cfg
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.state_dir = Path(state_dir or self.workspace / ".codeforge" / "pybox").resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.rootdir = self.state_dir / "root"
        self.rootdir.mkdir(exist_ok=True)
        self.probe_error = ""
        self.cgroup_cmd: list[str] = []
        self.env_status = "pendiente"
        self._env_checked = False

        mode = cfg.get("mode", "auto")
        if mode == "docker":  # configuraciones antiguas
            mode = "auto"
        self.backend = "local"
        if mode in ("auto", "pybox"):
            native = {"linux": "pybox-linux", "darwin": "pybox-macos", "win32": "pybox-windows"}.get(sys.platform)
            if native and self._probe(native):
                self.backend = native
            elif mode == "pybox":
                raise RuntimeError(f"PyBox no disponible: {self.probe_error or 'plataforma no soportada'}")
        if self.backend == "pybox-linux" and cfg.get("cgroups", "auto") != "off":
            self._probe_cgroups()
        self.kind = self.backend

    # ------------------------------------------------------------ detección
    def _probe(self, backend: str) -> bool:
        if backend == "pybox-macos" and not shutil.which("sandbox-exec"):
            self.probe_error = "sandbox-exec no encontrado"
            return False
        prev, self.backend = getattr(self, "backend", "local"), backend
        try:
            argv, kw = self._build(backend, "exit 0", None, False, {}, False)
            rc, _o, err = _exec(argv, timeout=30, **kw)
        except Exception as e:  # noqa: BLE001
            rc, err = 1, str(e)
        self.backend = prev
        if rc != 0:
            self.probe_error = err.strip()[-600:]
            return False
        return True

    def _probe_cgroups(self) -> None:
        exe = shutil.which("systemd-run")
        if not exe:
            return
        base = [exe] + ([] if os.getuid() == 0 else ["--user"]) + ["--scope", "--quiet", "--collect"]
        mem, pids, cpus = self.cfg.get("memory_mb", 2048), self.cfg.get("pids", 256), self.cfg.get("cpus", 2)
        props = []
        if mem:
            props += ["-p", f"MemoryMax={mem}M", "-p", "MemorySwapMax=0"]
        if pids:
            props += ["-p", f"TasksMax={pids}"]
        if cpus:
            props += ["-p", f"CPUQuota={int(cpus * 100)}%"]
        cmd = base + props + ["--"]
        try:
            rc, _o, _e = _exec(cmd + ["true"], timeout=15)
        except Exception:  # noqa: BLE001
            rc = 1
        if rc == 0:
            self.cgroup_cmd = cmd

    def describe(self) -> dict:
        return {"backend": self.backend, "features": FEATURES[self.backend] + (["cgroups (systemd)"] if self.cgroup_cmd else []),
                "workspace": str(self.workspace), "network_default": bool(self.cfg.get("network", False)),
                "python_env": self.env_status, "probe_error": self.probe_error}

    # ------------------------------------------------------------ entorno Python propio
    @property
    def venv(self) -> Path:
        return self.workspace / ".venv"

    @property
    def venv_python(self) -> Path:
        return self.venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    @property
    def python_cmd(self) -> str:
        self.ensure_env()
        return f'"{self.venv_python}"' if self.venv_python.exists() else f'"{base_python()}"'

    def ensure_env(self, force: bool = False) -> str:
        """Crea (dentro del contenedor) el entorno Python propio del workspace e instala los paquetes base."""
        if self._env_checked and not force:
            return self.env_status
        self._env_checked = True
        if not self.cfg.get("python_env", True):
            self.env_status = "desactivado"
            return self.env_status
        if os.path.lexists(self.venv_python) and not self._venv_ok():
            # carpeta movida o Python portable actualizado: se reparan los enlaces del entorno
            bindir = self.venv_python.parent
            for f in bindir.iterdir():
                if f.is_symlink() and not f.exists():
                    f.unlink()  # enlaces rotos: venv --upgrade los vuelve a crear
            self.run(f'"{base_python()}" -m venv --upgrade "{self.venv}"', timeout=300, _env=False)
        if not self.venv_python.exists():
            r = self.run(f'"{base_python()}" -m venv "{self.venv}"', timeout=300, _env=False)
            if r["returncode"] != 0:
                self.env_status = "error al crear .venv: " + (r["stderr"] or r["stdout"]).strip()[-300:]
                return self.env_status
        pkgs = list(self.cfg.get("python_packages", ["pytest"]))
        marker = self.venv / ".pybox_packages"
        have = set(marker.read_text().split()) if marker.exists() else set()
        missing = [p for p in pkgs if p not in have]
        if missing:
            r = self.run(f'"{self.venv_python}" -m pip install -q {" ".join(missing)}', timeout=900,
                         network=True, _env=False)
            if r["returncode"] == 0:
                marker.write_text("\n".join(sorted(have | set(missing))))
                self.env_status = "listo"
            else:
                why = (r["stderr"] or r["stdout"]).strip().splitlines()[-1:] or [""]
                self.env_status = f"listo (sin {', '.join(missing)}: {why[0][:160]})"
        else:
            self.env_status = "listo"
        return self.env_status

    def _venv_ok(self) -> bool:
        if not self.venv_python.exists():
            return False
        cfgf = self.venv / "pyvenv.cfg"
        try:
            home = next((l.split("=", 1)[1].strip() for l in cfgf.read_text().splitlines()
                         if l.strip().startswith("home")), "")
        except OSError:
            return False
        return bool(home) and os.path.isdir(home)

    # ------------------------------------------------------------ construcción del lanzamiento
    def _cwd(self, cwd: str | None) -> Path:
        p = (self.workspace / (cwd or ".")).resolve()
        if p != self.workspace and self.workspace not in p.parents:
            raise PermissionError("cwd fuera del workspace")
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _env(self, network: bool, extra: dict | None) -> dict:
        ws = str(self.workspace)
        if os.name == "nt":
            env = {k: os.environ[k] for k in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP",
                                              "TMP", "USERPROFILE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS")
                   if k in os.environ}
            env["PATH"] = os.pathsep.join([str(self.venv / "Scripts"), os.environ.get("PATH", "")])
        else:
            std = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
            base_bin = os.path.dirname(base_python())
            path = [str(self.venv / "bin"), std] + ([base_bin] if base_bin not in std.split(":") else [])
            env = {"PATH": ":".join(path), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
                   "TERM": os.environ.get("TERM", "xterm-256color")}
            if self.backend == "pybox-linux":
                env.update(HOME="/tmp", TMPDIR="/tmp", USER="root")
            else:
                env.update(HOME=os.environ.get("HOME", ws), TMPDIR=os.environ.get("TMPDIR", "/tmp"))
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                   CODEFORGE_SANDBOX=self.backend, CODEFORGE_WORKSPACE=ws)
        if self.venv_python.exists():
            env["VIRTUAL_ENV"] = str(self.venv)
        if network:
            env.update({k: os.environ[k] for k in PROXY_VARS + CERT_VARS if k in os.environ})
        elif self.backend != "pybox-linux":  # sin namespace de red: proxy inexistente
            env.update(DEAD_PROXY)
        env.update(extra or {})
        return env

    def _linux_mounts(self) -> tuple[list[dict], list[str]]:
        mounts: list[dict] = []
        covered: list[str] = []

        def under(p: str) -> bool:
            return any(p == c or p.startswith(c.rstrip("/") + "/") for c in covered)

        def add(path: str, ro: bool = True, required: bool = False) -> None:
            if not os.path.lexists(path) or (ro and under(path)):
                return
            if os.path.islink(path) and os.path.dirname(path) == "/":  # /bin -> usr/bin (usrmerge)
                mounts.append({"dst": path, "link": os.readlink(path)})
                return
            mounts.append({"src": os.path.realpath(path), "dst": path, "ro": ro, "required": required})
            if ro:
                covered.append(path)

        for p in ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/opt"):
            add(p, required=(p == "/usr"))
        for name in ETC_ENTRIES:
            for m in sorted(glob.glob(f"/etc/{name}")):
                add(m)
        for p in (sys.base_prefix, os.path.dirname(base_python())):
            add(p)
        for var in CERT_VARS:
            if os.environ.get(var) and os.path.exists(os.environ[var]):
                add(os.environ[var])
        for p in self.cfg.get("extra_ro", []) or []:
            add(os.path.abspath(os.path.expanduser(p)))
        add(str(self.workspace), ro=False, required=True)
        for p in self.cfg.get("extra_rw", []) or []:
            add(os.path.abspath(os.path.expanduser(p)), ro=False)
        return mounts, covered

    def _build(self, backend: str, command: str, cwd: str | None, network: bool, env: dict | None,
               interactive: bool) -> tuple[list[str] | str, dict]:
        wd = str(self._cwd(cwd))
        environ = self._env(network, env)
        mem, cpu = self.cfg.get("memory_mb", 2048), self.cfg.get("cpu_seconds", 120)
        file_mb, pids = self.cfg.get("file_mb", 2048), self.cfg.get("pids", 256)

        if backend == "pybox-linux":
            mounts, _ = self._linux_mounts()
            ws = str(self.workspace)
            uid = os.getuid()
            spec = {
                "command": command, "cwd": wd, "env": environ, "network": network, "interactive": interactive,
                "rootdir": str(self.rootdir), "mounts": mounts, "tmp_mb": self.cfg.get("tmp_mb", 512),
                "mask": [f"{ws}/.codeforge"], "unmask": [f"{ws}/.codeforge/tmp"],
                "links": {} if ws == "/workspace" else {"/workspace": ws},
                "seccomp": self.cfg.get("seccomp", True),
                "limits": {"cpu_seconds": cpu, "file_mb": file_mb, "nofile": 4096,
                           "memory_mb": 0 if self.cgroup_cmd else mem,
                           "nproc": 0 if (self.cgroup_cmd or uid == 0 or not pids) else _count_user_procs(uid) + pids},
            }
            argv = self.cgroup_cmd + [sys.executable, "-I", "-S", str(PKG_DIR / "linux_init.py"), json.dumps(spec)]
            return argv, {}

        if backend == "pybox-macos":
            q = lambda p: os.path.realpath(p).replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
            ws, home = q(self.workspace), q(os.path.expanduser("~"))
            extra = list(self.cfg.get("extra_ro", []) or []) + list(self.cfg.get("extra_rw", []) or [])
            readable = " ".join(f'(subpath "{q(p)}")' for p in {ws, sys.base_prefix, sys.prefix,
                                                                 os.path.dirname(base_python()), *extra})
            writable = " ".join(f'(subpath "{q(p)}")' for p in self.cfg.get("extra_rw", []) or [])
            profile = f"""(version 1)
(allow default)
(deny file-write*)
(allow file-write* (subpath "{ws}") {writable} (subpath "/private/tmp") (subpath "/private/var/folders")
       (literal "/dev/null") (literal "/dev/zero") (literal "/dev/dtracehelper") (regex #"^/dev/tty") (regex #"^/dev/fd/"))
(deny file-read* (subpath "{home}"))
(allow file-read* {readable})
(deny process-exec (literal "/usr/bin/sudo") (literal "/usr/bin/su") (literal "/usr/bin/osascript"))
"""
            if not network:
                profile += "(deny network*)\n(allow network* (remote unix-socket))\n"
            return (["sandbox-exec", "-p", profile, "/bin/sh", "-c", command],
                    {"cwd": wd, "env": environ, "preexec_fn": _rlimits(cpu, mem, file_mb)})

        if backend == "pybox-windows":
            spec = {"command": command, "cwd": wd, "env": environ,
                    "limits": {"memory_mb": mem, "pids": pids, "cpu_seconds": cpu}}
            return [sys.executable, "-I", "-S", str(PKG_DIR / "windows_job.py"), json.dumps(spec)], {}

        kw: dict = {"cwd": wd, "env": environ, "shell": True}
        if os.name == "posix":
            kw["preexec_fn"] = _rlimits(cpu, mem, file_mb)
        return command, kw

    # ------------------------------------------------------------ API
    def run(self, command: str, cwd: str | None = None, timeout: int | None = None,
            network: bool | None = None, env: dict | None = None, interactive: bool = False,
            _env: bool = True) -> dict:
        if _env:
            self.ensure_env()
        timeout = timeout or self.cfg.get("timeout", 180)
        net = bool(self.cfg.get("network", False) if network is None else network)
        t0 = time.time()
        argv, kw = self._build(self.backend, command, cwd, net, env, interactive)
        if isinstance(argv, str):
            kw.pop("shell", None)
            rc, out, err = _exec(argv, shell=True, timeout=timeout, capture=not interactive, **kw)
        else:
            rc, out, err = _exec(argv, timeout=timeout, capture=not interactive, **kw)
        return {"returncode": rc, "stdout": out, "stderr": err, "duration": round(time.time() - t0, 2),
                "sandbox": self.backend}

    def run_python(self, code: str, timeout: int | None = None, cwd: str | None = None) -> dict:
        tmp = self.workspace / ".codeforge" / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        f = tmp / f"snippet_{uuid.uuid4().hex[:8]}.py"
        f.write_text(code, encoding="utf-8")
        try:
            return self.run(f'{self.python_cmd} "{f}"', cwd=cwd, timeout=timeout)
        finally:
            f.unlink(missing_ok=True)

    def shell(self, network: bool | None = None) -> int:
        """Shell interactiva dentro del contenedor."""
        sh = "exec bash -i 2>/dev/null || exec sh -i" if os.name != "nt" else "cmd"
        return self.run(sh, interactive=True, network=network, timeout=10 ** 7)["returncode"]


def run_host(command: str, cwd: str | None = None, timeout: int = 300) -> dict:
    """Ejecuta en el anfitrión SIN aislamiento (solo tras pasar la política)."""
    t0 = time.time()
    rc, out, err = _exec(command, shell=True, timeout=timeout, cwd=cwd)
    return {"returncode": rc, "stdout": out, "stderr": err, "duration": round(time.time() - t0, 2), "sandbox": "host"}
