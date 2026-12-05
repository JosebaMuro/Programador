"""PyBox — arranque del contenedor en Linux (solo biblioteca estándar).

Se ejecuta como ``python linux_init.py '<spec JSON>'`` y construye un contenedor
con las mismas piezas que usa un runtime OCI, pero escrito en Python:

  * user namespace  : el proceso es "root" dentro, pero un usuario sin privilegios fuera
  * pid namespace   : solo ve sus propios procesos; al terminar, el kernel mata a todos
  * mount namespace : raíz nueva (tmpfs) con pivot_root; el sistema se monta en solo lectura
                      y solo el workspace es escribible; el resto del disco (tu $HOME…) no existe
  * net namespace   : sin red (solo loopback) salvo que se pida red
  * uts / ipc / cgroup namespaces
  * rlimits, no_new_privs y filtro seccomp-BPF que bloquea syscalls de escape
    (mount, ptrace, unshare/setns, bpf, módulos del kernel, kexec, reboot…)

Estructura de procesos::

    launcher (fuera)  ──fork──►  init PID 1 (dentro)  ──fork──►  /bin/sh -c <comando>
       espera y devuelve            monta, pivota, recoge
       el código de salida          zombis, PDEATHSIG
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import fcntl
import json
import os
import platform
import resource
import signal
import socket
import struct
import sys

libc = ctypes.CDLL(ctypes.util.find_library("c") or None, use_errno=True)
libc.mount.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p]
libc.umount2.argtypes = [ctypes.c_char_p, ctypes.c_int]
libc.unshare.argtypes = [ctypes.c_int]
libc.sethostname.argtypes = [ctypes.c_char_p, ctypes.c_size_t]

CLONE_NEWNS, CLONE_NEWCGROUP, CLONE_NEWUTS = 0x00020000, 0x02000000, 0x04000000
CLONE_NEWIPC, CLONE_NEWUSER, CLONE_NEWPID, CLONE_NEWNET = 0x08000000, 0x10000000, 0x20000000, 0x40000000
NS_FLAGS = CLONE_NEWNS | CLONE_NEWCGROUP | CLONE_NEWUTS | CLONE_NEWIPC | CLONE_NEWUSER | CLONE_NEWPID | CLONE_NEWNET
MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC = 1, 2, 4, 8
MS_REMOUNT, MS_BIND, MS_REC, MS_PRIVATE = 32, 4096, 16384, 1 << 18
MS_NOATIME, MS_NODIRATIME, MS_RELATIME = 1024, 2048, 1 << 21
MNT_DETACH = 2
PR_SET_PDEATHSIG, PR_SET_NO_NEW_PRIVS, PR_SET_SECCOMP = 1, 38, 22

ARCH = platform.machine().lower()
SYS_PIVOT_ROOT = {"x86_64": 155, "amd64": 155, "aarch64": 41, "arm64": 41}.get(ARCH)

# ---------------------------------------------------------------- seccomp
# syscall: (x86_64, aarch64)
DENY = {
    "mount": (165, 40), "umount2": (166, 39), "pivot_root": (155, 41), "chroot": (161, 51),
    "ptrace": (101, 117), "reboot": (169, 142), "kexec_load": (246, 104), "kexec_file_load": (320, 294),
    "init_module": (175, 105), "finit_module": (313, 273), "delete_module": (176, 106),
    "swapon": (167, 224), "swapoff": (168, 225), "unshare": (272, 97), "setns": (308, 268),
    "bpf": (321, 280), "perf_event_open": (298, 241), "keyctl": (250, 219), "add_key": (248, 217),
    "request_key": (249, 218), "userfaultfd": (323, 282), "open_by_handle_at": (304, 265),
    "name_to_handle_at": (303, 264), "process_vm_readv": (310, 270), "process_vm_writev": (311, 271),
    "settimeofday": (164, 170), "clock_settime": (227, 112), "adjtimex": (159, 171), "acct": (163, 89),
    "quotactl": (179, 60), "lookup_dcookie": (212, 18), "open_tree": (428, 428), "move_mount": (429, 429),
    "fsopen": (430, 430), "fsconfig": (431, 431), "fsmount": (432, 432), "fspick": (433, 433),
    "mount_setattr": (442, 442), "iopl": (172, None), "ioperm": (173, None),
}
SYS_CLONE = {"x86_64": 56, "aarch64": 220}
SYS_CLONE3 = 435
AUDIT_ARCH = {"x86_64": 0xC000003E, "aarch64": 0xC00000B7}
RET_ALLOW, RET_KILL, RET_ERRNO = 0x7FFF0000, 0x80000000, 0x00050000
LD_ABS, JEQ, JGE, JSET, RET = 0x20, 0x15, 0x35, 0x45, 0x06


class SockFprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]


def build_seccomp(arch: str) -> bytes | None:
    arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(arch, arch)
    if arch not in AUDIT_ARCH:
        return None
    idx = 0 if arch == "x86_64" else 1
    prog: list[tuple[int, int, int, int]] = []
    add = lambda code, k, jt=0, jf=0: prog.append((code, jt, jf, k))  # noqa: E731
    add(LD_ABS, 4)                                  # seccomp_data.arch
    add(JEQ, AUDIT_ARCH[arch], 1, 0)
    add(RET, RET_KILL)                              # arquitectura inesperada
    add(LD_ABS, 0)                                  # seccomp_data.nr
    if arch == "x86_64":                            # ABI x32: denegar
        add(JGE, 0x40000000, 0, 1)
        add(RET, RET_ERRNO | errno.EPERM)
    add(JEQ, SYS_CLONE3, 0, 1)                      # clone3 -> ENOSYS (glibc recurre a clone)
    add(RET, RET_ERRNO | errno.ENOSYS)
    add(JEQ, SYS_CLONE[arch], 0, 4)                 # clone con flags de namespace -> EPERM
    add(LD_ABS, 16)                                 # args[0] (32 bits bajos)
    add(JSET, NS_FLAGS, 0, 1)
    add(RET, RET_ERRNO | errno.EPERM)
    add(RET, RET_ALLOW)
    for nums in DENY.values():
        nr = nums[idx]
        if nr is None:
            continue
        add(JEQ, nr, 0, 1)
        add(RET, RET_ERRNO | errno.EPERM)
    add(RET, RET_ALLOW)
    return b"".join(struct.pack("HBBI", c, jt, jf, k) for c, jt, jf, k in prog)


def apply_seccomp() -> bool:
    blob = build_seccomp(ARCH)
    if blob is None:
        return False
    buf = ctypes.create_string_buffer(blob, len(blob))
    prog = SockFprog(len(blob) // 8, ctypes.cast(buf, ctypes.c_void_p))
    return libc.prctl(PR_SET_SECCOMP, 2, ctypes.byref(prog), 0, 0) == 0


# ---------------------------------------------------------------- utilidades
def log(msg: str) -> None:
    os.write(2, f"[pybox] {msg}\n".encode())


def check(ret: int, what: str) -> None:
    if ret != 0:
        e = ctypes.get_errno()
        raise OSError(e, f"{what}: {os.strerror(e)}")


def mount(src, dst, fstype, flags, data=None) -> None:
    enc = lambda s: s.encode() if isinstance(s, str) else s  # noqa: E731
    check(libc.mount(enc(src), enc(dst), enc(fstype), flags, enc(data)), f"mount {dst}")


def write(path: str, data: str) -> None:
    with open(path, "w") as f:
        f.write(data)


def locked_flags(path: str) -> int:
    """Flags que el kernel no deja quitar en un remontaje dentro de un user namespace."""
    f = os.statvfs(path).f_flag
    out = f & (MS_NOSUID | MS_NODEV | MS_NOEXEC)
    if f & os.ST_NOATIME:
        out |= MS_NOATIME
    if f & os.ST_NODIRATIME:
        out |= MS_NODIRATIME
    if f & getattr(os, "ST_RELATIME", 4096):
        out |= MS_RELATIME
    return out


def bind(src: str, dst: str, ro: bool) -> None:
    if os.path.isdir(src):
        os.makedirs(dst, exist_ok=True)
    else:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "a").close()
    mount(src, dst, None, MS_BIND | MS_REC)
    if ro:
        mount(None, dst, None, MS_BIND | MS_REMOUNT | MS_RDONLY | locked_flags(src))


def loopback_up() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        req = struct.pack("16sH22x", b"lo", 0)
        flags = struct.unpack("16sH22x", fcntl.ioctl(s, 0x8913, req))[1]     # SIOCGIFFLAGS
        fcntl.ioctl(s, 0x8914, struct.pack("16sH22x", b"lo", flags | 0x1))  # SIOCSIFFLAGS |= IFF_UP
    finally:
        s.close()


# ---------------------------------------------------------------- construcción de la raíz
def build_root(spec: dict) -> None:
    root = spec["rootdir"]
    j = lambda p: root + p  # noqa: E731
    mount(None, "/", None, MS_REC | MS_PRIVATE)
    mount("tmpfs", root, "tmpfs", MS_NOSUID | MS_NODEV, "size=16m,mode=0755")
    # /tmp primero: si el workspace vive bajo /tmp, su montaje queda encima y no oculto
    os.makedirs(j("/tmp"), exist_ok=True)
    mount("tmpfs", j("/tmp"), "tmpfs", MS_NOSUID | MS_NODEV, f"size={spec['tmp_mb']}m,mode=1777")

    for e in spec["mounts"]:
        dst = j(e["dst"])
        if "link" in e:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.symlink(e["link"], dst)
            continue
        try:
            bind(e["src"], dst, e.get("ro", True))
        except OSError as ex:
            if e.get("required"):
                raise
            log(f"aviso: no se pudo montar {e['dst']} ({ex.strerror})")

    for m in spec.get("mask", []):          # oculta datos internos del agente (backups, checkpoints)
        if os.path.isdir(j(m)):
            mount("tmpfs", j(m), "tmpfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, "size=1m,mode=0755")
    for u in spec.get("unmask", []):
        os.makedirs(u, exist_ok=True)
        bind(u, j(u), ro=False)

    # /proc propio del pid namespace (o el del anfitrión si el kernel no lo permite)
    os.makedirs(j("/proc"), exist_ok=True)
    try:
        mount("proc", j("/proc"), "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC)
    except OSError:
        mount("/proc", j("/proc"), None, MS_BIND | MS_REC)

    # /sys en solo lectura (best-effort)
    os.makedirs(j("/sys"), exist_ok=True)
    try:
        mount("sysfs", j("/sys"), "sysfs", MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC)
    except OSError:
        try:
            bind("/sys", j("/sys"), ro=True)
        except OSError:
            pass

    # /dev mínimo
    dev = j("/dev")
    os.makedirs(dev, exist_ok=True)
    mount("tmpfs", dev, "tmpfs", MS_NOSUID | MS_NOEXEC, "size=64k,mode=0755")
    for d in ("null", "zero", "full", "random", "urandom", "tty"):
        try:
            open(f"{dev}/{d}", "a").close()
            mount(f"/dev/{d}", f"{dev}/{d}", None, MS_BIND)
        except OSError:
            pass
    for name, target in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"),
                         ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
        os.symlink(target, f"{dev}/{name}")
    os.makedirs(f"{dev}/shm", exist_ok=True)
    mount("tmpfs", f"{dev}/shm", "tmpfs", MS_NOSUID | MS_NODEV, "size=256m,mode=1777")
    os.makedirs(f"{dev}/pts", exist_ok=True)
    try:
        mount("devpts", f"{dev}/pts", "devpts", MS_NOSUID | MS_NOEXEC, "newinstance,ptmxmode=0666,mode=0620")
        os.symlink("pts/ptmx", f"{dev}/ptmx")
    except OSError:
        pass

    for link, target in spec.get("links", {}).items():
        if not os.path.lexists(j(link)):
            os.makedirs(os.path.dirname(j(link)), exist_ok=True)
            os.symlink(target, j(link))

    # pivot_root: la raíz antigua desaparece por completo
    os.makedirs(j("/.oldroot"), exist_ok=True)
    if SYS_PIVOT_ROOT is not None:
        check(libc.syscall(SYS_PIVOT_ROOT, root.encode(), j("/.oldroot").encode()), "pivot_root")
        os.chdir("/")
        check(libc.umount2(b"/.oldroot", MNT_DETACH), "umount oldroot")
        os.rmdir("/.oldroot")
    else:  # arquitectura sin número conocido: chroot (menos estricto)
        os.chroot(root)
        os.chdir("/")
    try:  # la raíz tmpfs pasa a solo lectura
        mount(None, "/", None, MS_REMOUNT | MS_RDONLY | MS_NOSUID | MS_NODEV)
    except OSError:
        pass


def apply_limits(spec: dict) -> None:
    lim = spec["limits"]

    def setl(res, val):
        try:
            resource.setrlimit(res, (val, val))
        except (ValueError, OSError):
            pass

    if lim.get("cpu_seconds"):
        resource.setrlimit(resource.RLIMIT_CPU, (lim["cpu_seconds"], lim["cpu_seconds"] + 5))
    if lim.get("memory_mb"):
        setl(resource.RLIMIT_AS, lim["memory_mb"] * 1024 * 1024)
    if lim.get("file_mb"):
        setl(resource.RLIMIT_FSIZE, lim["file_mb"] * 1024 * 1024)
    if lim.get("nproc"):
        setl(resource.RLIMIT_NPROC, lim["nproc"])
    setl(resource.RLIMIT_NOFILE, lim.get("nofile", 4096))
    setl(resource.RLIMIT_CORE, 0)


# ---------------------------------------------------------------- procesos
def exit_code(status: int) -> int:
    code = os.waitstatus_to_exitcode(status)
    return 128 - code if code < 0 else code


def container_init(spec: dict, alive_fd: int) -> None:
    """PID 1 del contenedor."""
    import select

    libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
    # dentro del pid namespace getppid() es 0: se usa una tubería para saber si el lanzador sigue vivo
    if select.select([alive_fd], [], [], 0)[0]:  # EOF = el lanzador murió antes del prctl
        os._exit(137)
    os.close(alive_fd)
    check(libc.unshare(CLONE_NEWNS), "unshare mount")
    build_root(spec)
    try:
        libc.sethostname(b"pybox", 5)
    except Exception:
        pass
    if not spec["network"]:
        try:
            loopback_up()
        except OSError as e:
            log(f"aviso: loopback ({e})")

    main = os.fork()
    if main == 0:
        try:
            if not spec.get("interactive"):
                os.setsid()
            apply_limits(spec)
            check(libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0), "no_new_privs")
            if spec.get("seccomp", True) and not apply_seccomp():
                log("aviso: seccomp no disponible en esta arquitectura")
            os.chdir(spec["cwd"])
            os.execve("/bin/sh", ["/bin/sh", "-c", spec["command"]], spec["env"])
        except BaseException as e:  # noqa: BLE001
            log(f"error al lanzar el comando: {e}")
            os._exit(127)
    code = 1
    while True:  # PID 1: recoge zombis hasta que termina el comando principal
        try:
            pid, status = os.wait()
        except ChildProcessError:
            break
        except InterruptedError:
            continue
        if pid == main:
            code = exit_code(status)
            break
    os._exit(code)  # al salir PID 1, el kernel mata al resto del contenedor


def main() -> None:
    spec = json.loads(sys.argv[1])
    uid, gid = os.getuid(), os.getgid()
    flags = CLONE_NEWUSER | CLONE_NEWPID | CLONE_NEWUTS | CLONE_NEWIPC | CLONE_NEWCGROUP
    if not spec["network"]:
        flags |= CLONE_NEWNET
    try:
        check(libc.unshare(flags), "unshare")
        try:
            write("/proc/self/setgroups", "deny")
        except OSError:
            pass
        write("/proc/self/uid_map", f"0 {uid} 1")
        write("/proc/self/gid_map", f"0 {gid} 1")
    except OSError as e:
        log(f"no se pudo crear el contenedor: {e}. ¿Namespaces de usuario deshabilitados? "
            "(Ubuntu ≥23.10: sysctl kernel.apparmor_restrict_unprivileged_userns=0)")
        sys.exit(125)
    alive_r, alive_w = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(alive_w)
        try:
            container_init(spec, alive_r)
        except BaseException as e:  # noqa: BLE001
            log(f"error preparando el contenedor: {e}")
            os._exit(125)
    os.close(alive_r)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda s, f: os.kill(child, signal.SIGKILL))
    while True:
        try:
            _, status = os.waitpid(child, 0)
            break
        except InterruptedError:
            continue
    sys.exit(exit_code(status))


if __name__ == "__main__":
    main()
