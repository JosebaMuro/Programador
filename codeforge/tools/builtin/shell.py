"""Ejecución de comandos, Python, tests y gestión de paquetes."""
from __future__ import annotations

import shutil

from codeforge.sandbox import run_host
from codeforge.tools.base import ToolResult, tool


def _fmt(r: dict) -> ToolResult:
    text = f"[exit {r['returncode']} · {r['duration']}s · {r['sandbox']}]\n"
    if r["stdout"]:
        text += f"STDOUT:\n{r['stdout']}\n"
    if r["stderr"]:
        text += f"STDERR:\n{r['stderr']}\n"
    return ToolResult(r["returncode"] == 0, text if r["returncode"] == 0 else None,
                      error="" if r["returncode"] == 0 else text)


@tool("run_shell", "Ejecuta un comando de shell. target=sandbox (aislado, por defecto) o host (sistema anfitrión)",
      params={"command": {"type": "string"}, "cwd": {"type": "string", "description": "relativo al workspace"},
              "target": {"type": "string", "enum": ["sandbox", "host"]},
              "timeout": {"type": "integer"}, "network": {"type": "boolean"}},
      required=["command"], scope="sandbox")
def run_shell(ctx, command, cwd=None, target="sandbox", timeout=None, network=None):
    if target == "host":
        ctx.policy.check_command(command, "host")
        wd = str(ctx.workspace / cwd) if cwd else str(ctx.workspace)
        return _fmt(run_host(command, cwd=wd, timeout=timeout or 300))
    ctx.policy.check_command(command, "sandbox")
    return _fmt(ctx.sandbox.run(command, cwd=cwd, timeout=timeout, network=network))


@tool("run_python", "Ejecuta un fragmento de código Python en el sandbox y devuelve su salida",
      params={"code": {"type": "string"}, "cwd": {"type": "string"}, "timeout": {"type": "integer"}},
      required=["code"], scope="sandbox")
def run_python(ctx, code, cwd=None, timeout=None):
    return _fmt(ctx.sandbox.run_python(code, timeout=timeout, cwd=cwd))


@tool("run_tests", "Ejecuta los tests del proyecto (pytest si está en el entorno del contenedor, si no unittest)",
      params={"path": {"type": "string", "description": "directorio o fichero de tests"},
              "args": {"type": "string"}}, scope="sandbox")
def run_tests(ctx, path=".", args=""):
    py = ctx.sandbox.python_cmd
    r = ctx.sandbox.run(f"{py} -m pytest -q {path} {args}", timeout=600)
    if r["returncode"] == 5:  # pytest: no se recogieron tests
        return ToolResult(True, "No hay tests en el proyecto (considera crearlos).")
    if "No module named pytest" in r["stderr"]:
        # sin pytest (p. ej. la app de Android, sin pip): ejecutor mínimo compatible con pytest y unittest
        from pathlib import Path as _P

        src = (_P(__file__).resolve().parents[2] / "minitest.py").read_text(encoding="utf-8")
        r = ctx.sandbox.run_python(f"import sys\nsys.argv = ['minitest', {str(path)!r}]\n" + src, timeout=600)
        if r["returncode"] == 5:
            return ToolResult(True, "No hay tests en el proyecto (considera crearlos).")
    return _fmt(r)


@tool("lint_code", "Comprueba el código con ruff (o py_compile). strict=false: solo errores reales "
                   "(sintaxis, nombres no definidos); strict=true: también estilo",
      params={"path": {"type": "string"}, "strict": {"type": "boolean"}}, required=["path"], scope="sandbox")
def lint_code(ctx, path, strict=False):
    p = ctx.policy.check_path(path, write=False)
    if shutil.which("ruff"):
        rules = "" if strict else "--isolated --select E9,F63,F7,F82"
        return _fmt(run_host(f'ruff check {rules} "{p}"', cwd=str(ctx.workspace), timeout=120))
    files = [p] if p.is_file() else list(p.rglob("*.py"))
    errors = []
    for f in files:
        try:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")
        except SyntaxError as e:
            errors.append(f"{f}:{e.lineno}: {e.msg}")
    return ToolResult(not errors, f"OK ({len(files)} ficheros)" if not errors else None, "\n".join(errors))


@tool("install_package", "Instala un paquete. manager: pip | npm (en el contenedor PyBox, con red solo para la "
                         "instalación) | apt | winget | choco | brew (en el anfitrión, pide permiso)",
      params={"package": {"type": "string"}, "manager": {"type": "string"}}, required=["package"])
def install_package(ctx, package, manager="pip"):
    if manager == "pip":
        return _fmt(ctx.sandbox.run(f"{ctx.sandbox.python_cmd} -m pip install {package}", network=True, timeout=900))
    if manager == "npm":
        return _fmt(ctx.sandbox.run(f"npm install {package}", network=True, timeout=900))
    cmds = {"apt": f"sudo apt-get install -y {package}", "winget": f"winget install -e --id {package}",
            "choco": f"choco install -y {package}", "brew": f"brew install {package}"}
    if manager not in cmds:
        return ToolResult(False, error=f"Gestor no soportado: {manager}")
    ctx.policy.check_command(cmds[manager], "host")
    return _fmt(run_host(cmds[manager], timeout=1800))


@tool("git", "Ejecuta git dentro del workspace (status, diff, add, commit, log, clone, branch…)",
      params={"args": {"type": "string", "description": "argumentos, p.ej. 'status -s'"},
              "cwd": {"type": "string"}}, required=["args"])
def git(ctx, args, cwd=None):
    if not shutil.which("git"):
        return ToolResult(False, error="git no está instalado")
    if any(bad in args for bad in ("push --force", "push -f", "reset --hard origin")):
        ctx.policy.require_host(f"Operación git destructiva: git {args}")
    wd = ctx.policy.check_path(cwd or ".", write=True)
    return _fmt(run_host(f"git {args}", cwd=str(wd), timeout=600))
