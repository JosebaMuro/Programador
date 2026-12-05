# PyBox, el contenedor propio

CodeForge ejecuta el código que escribe dentro de **PyBox**, un contenedor escrito en Python con la
biblioteca estándar (`ctypes` contra el kernel). No necesita Docker, root, demonios ni imágenes, y crear
un contenedor cuesta unos 50 ms por comando.

```bash
codeforge sandbox status                     # qué aislamiento hay en este equipo y por qué
codeforge sandbox shell [--network]          # entrar en el contenedor
codeforge sandbox exec "python -m pytest"    # ejecutar algo dentro
codeforge sandbox setup                      # (re)crear el Python del contenedor
```

## Linux (y WSL2): aislamiento completo

```
launcher (fuera) ──fork──► init, PID 1 (dentro) ──fork──► /bin/sh -c <comando>
  espera y devuelve           monta, pivota, recoge          rlimits, no_new_privs,
  el código de salida         zombis, muere con el padre     seccomp, exec
```

| Mecanismo | Efecto |
|---|---|
| Namespace de **usuario** | Dentro eres «root», fuera un usuario sin privilegios |
| Namespace de **PID** | Solo se ven los procesos del contenedor; al terminar el comando (o vencer el tiempo) el kernel mata a **todos**, incluidos los que quedaron en segundo plano |
| Namespace de **montaje** + `pivot_root` | Raíz nueva en memoria; `/usr`, `/bin`, `/lib`, `/opt` y una selección de `/etc` del anfitrión **en solo lectura**; el **workspace es lo único escribible**; tu carpeta personal y el resto del disco **no existen** dentro |
| Namespace de **red** | Sin red (solo loopback) salvo `network: true` o `--network`; `install_package` abre la red solo mientras instala |
| Namespaces **UTS, IPC, cgroup** | Nombre de equipo propio (`pybox`), IPC y cgroups aislados |
| **seccomp-BPF** | Bloquea `mount`, `umount2`, `pivot_root`, `chroot`, `ptrace`, `unshare`, `setns`, `bpf`, `perf_event_open`, `keyctl`, carga de módulos, `kexec`, `reboot`, `swapon`, cambio de hora, `process_vm_*`, la API nueva de montaje y `clone` con flags de namespace; `clone3` devuelve ENOSYS para que glibc use `clone` |
| `no_new_privs` | Ningún binario setuid puede ganar privilegios |
| **rlimits** | CPU, memoria, tamaño de fichero, ficheros abiertos, procesos; sin volcados de memoria |
| **cgroups** (si existe `systemd-run`) | Límites de memoria, procesos y CPU del contenedor completo |
| Datos internos ocultos | `workspace/.codeforge` (copias de seguridad, checkpoints, capturas) se tapa con un tmpfs; solo se ve `workspace/.codeforge/tmp` |

Si `doctor` muestra `PyBox: local`, tu sistema bloquea los namespaces de usuario sin privilegios:

- Ubuntu ≥ 23.10: `sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`
  (permanente: añádelo a `/etc/sysctl.d/60-userns.conf`)
- Debian antiguo: `sudo sysctl -w kernel.unprivileged_userns_clone=1`

## macOS

`sandbox-exec` (Seatbelt) con un perfil generado: escritura solo en el workspace y en los temporales,
lectura de tu carpeta personal denegada (salvo el workspace y el Python), red denegada, sin `sudo`/`su`/
`osascript`, más rlimits.

## Windows

Job Object: límites de memoria, procesos y CPU; si el comando termina o vence el tiempo, mueren todos sus
procesos; sin portapapeles, sin cambiar de escritorio, sin apagar el equipo ni tocar parámetros del sistema.
La red se corta con un proxy inexistente. **No aísla ficheros**: para eso usa CodeForge dentro de WSL2.

## Android (Termux)

Android no permite namespaces de usuario sin root: PyBox funciona en modo `local` (subproceso con
rlimits). El agente sigue trabajando solo dentro del workspace por su política de rutas.

## El Python del contenedor

Cada workspace tiene su entorno en `workspace/.venv`, creado **dentro** del contenedor con pytest.
`install_package` (pip/npm) instala ahí. Si mueves la carpeta de CodeForge, el entorno se repara solo en el
siguiente uso.

## Configuración

Ver la sección `sandbox` en [Configuración](CONFIGURACION.md): modo, red, tiempo, memoria, procesos, `/tmp`,
seccomp, cgroups y rutas extra del anfitrión (`extra_ro`, `extra_rw`).
