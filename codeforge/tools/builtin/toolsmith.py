"""Toolsmith: el agente crea, mejora, versiona y revierte sus propias herramientas.

Ciclo de vida de un cambio:
  1. análisis estático (sintaxis, decorador @tool, avisos de llamadas peligrosas)
  2. prueba aislada en subproceso con los tests que escribe el propio agente
  3. si pasa: se archiva la versión anterior y se publica en ``tools.user_dir``
  4. el registro la recarga en caliente; queda disponible en el siguiente paso
  5. rollback a cualquier versión anterior (o eliminación, que restaura la integrada)
"""
from __future__ import annotations

import ast
import inspect
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

from codeforge.tools.base import ToolResult, tool

RISKY = {"system", "rmtree", "eval", "exec", "popen", "remove", "unlink", "kill", "format"}
HOST_MODULES = {"pyautogui", "subprocess", "psutil", "pyperclip", "ctypes", "winreg"}
PKG_ROOT = Path(__file__).resolve().parents[3]


def _manifest_path(ctx) -> Path:
    return ctx.registry.user_dir / "_manifest.json"


def _manifest(ctx) -> dict:
    p = _manifest_path(ctx)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save_manifest(ctx, m: dict) -> None:
    _manifest_path(ctx).write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def static_check(code: str) -> tuple[list[str], list[str], list[dict]]:
    """Devuelve (errores, avisos, herramientas declaradas)."""
    errors, warnings, declared = [], [], []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"SyntaxError línea {e.lineno}: {e.msg}"], [], []
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ""
            if name in RISKY:
                warnings.append(f"Llamada sensible '{name}' en línea {node.lineno}")
        elif isinstance(node, ast.FunctionDef):
            for d in node.decorator_list:
                if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "tool":
                    kw = {k.arg: k.value for k in d.keywords}
                    tname = d.args[0].value if d.args and isinstance(d.args[0], ast.Constant) else node.name
                    scope = kw["scope"].value if "scope" in kw and isinstance(kw["scope"], ast.Constant) else "workspace"
                    declared.append({"name": tname, "scope": scope, "func": node.name})
                    if not node.args.args or node.args.args[0].arg != "ctx":
                        errors.append(f"La función {node.name} debe recibir 'ctx' como primer parámetro")
    if not declared:
        errors.append("No hay ninguna función decorada con @tool(...)")
    if imports & HOST_MODULES and all(d["scope"] != "host" for d in declared):
        warnings.append(f"Usa {sorted(imports & HOST_MODULES)} pero no declara scope='host'; "
                        "las acciones sobre el anfitrión deben declararlo")
    return errors, warnings, declared


def _run_validation(ctx, code: str, tests: str) -> dict:
    """Ejecuta los tests de la herramienta candidata dentro de un contenedor PyBox desechable:
    sin red, sin ver el disco del anfitrión y con el código de CodeForge en solo lectura."""
    from codeforge.sandbox import Sandbox

    with tempfile.TemporaryDirectory(prefix="cf_tool_") as tmp:
        t = Path(tmp).resolve()
        (t / "candidate.py").write_text(code, encoding="utf-8")
        (t / "tests.py").write_text(tests or "", encoding="utf-8")
        mode = "local" if getattr(ctx.sandbox, "backend", "local") == "local" else "auto"
        box = Sandbox({"mode": mode, "timeout": 120, "network": False, "python_env": False, "cgroups": "off",
                       "extra_ro": [str(PKG_ROOT), sys.prefix]}, t, state_dir=t / ".state")
        r = box.run(f'"{sys.executable}" -m codeforge.tools.validate "{t / "candidate.py"}" "{t / "tests.py"}" "{t / "ws"}"',
                    env={"PYTHONPATH": str(PKG_ROOT)}, timeout=120)
        if r["returncode"] == -9:
            return {"ok": False, "error": "Los tests superaron 120 s"}
        lines = r["stdout"].strip().splitlines()
        try:
            res = json.loads(lines[-1])
        except (json.JSONDecodeError, IndexError):
            res = {"ok": False, "error": r["stderr"][-2000:] or r["stdout"][-2000:]}
        res["stdout"] = "\n".join(lines[:-1])[-1500:]
        res["sandbox"] = box.backend
        return res


def _publish(ctx, name: str, code: str, tests: str, reason: str, allow_override: bool) -> ToolResult:
    errors, warnings, declared = static_check(code)
    if errors:
        return ToolResult(False, error="Análisis estático fallido:\n" + "\n".join(errors))
    names = {d["name"] for d in declared}
    builtin_clash = names & set(ctx.registry.builtin_specs)
    if builtin_clash and not allow_override:
        return ToolResult(False, error=f"{sorted(builtin_clash)} ya existen como integradas. "
                                       "Usa otro nombre o override=true para sustituirlas.")
    manifest = _manifest(ctx)
    for n in names:  # evita que dos plugins definan la misma herramienta
        for other, meta in manifest.items():
            if other != name and n in meta.get("tools", []):
                return ToolResult(False, error=f"La herramienta '{n}' ya la define el plugin '{other}'")
    val = _run_validation(ctx, code, tests)
    if not val.get("ok"):
        return ToolResult(False, error=f"Validación fallida:\n{val.get('error')}\n{val.get('stdout', '')}")

    target = ctx.registry.user_dir / f"{name}.py"
    entry = manifest.get(name, {"versions": [], "current": 0})
    vdir = ctx.registry.user_dir / "_versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    new_v = max([v["v"] for v in entry["versions"]] + [0]) + 1
    (vdir / f"v{new_v}.py").write_text(code, encoding="utf-8")
    (vdir / f"v{new_v}_tests.py").write_text(tests or "", encoding="utf-8")
    entry["versions"].append({"v": new_v, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "reason": reason,
                              "warnings": warnings})
    entry.update(current=new_v, tools=sorted(names))
    manifest[name] = entry
    target.write_text(code, encoding="utf-8")
    _save_manifest(ctx, manifest)
    ctx.registry.refresh()
    if name + ".py" in ctx.registry.load_errors:
        return ToolResult(False, error=f"Publicada pero falló al cargar:\n{ctx.registry.load_errors[name + '.py']}")
    ctx.memory.add_lesson(f"Herramienta propia '{name}' v{new_v} ({', '.join(sorted(names))}): {reason}",
                          ["toolsmith"])
    msg = f"Plugin '{name}' v{new_v} publicado y cargado. Herramientas: {sorted(names)}"
    if warnings:
        msg += "\nAvisos: " + "; ".join(warnings)
    return ToolResult(True, msg)


@tool("create_tool", "Crea una NUEVA herramienta (plugin Python con @tool) validada con tests propios. "
                     "El código debe importar `from codeforge.tools.base import tool, ToolResult`; la función recibe "
                     "ctx (workspace, sandbox, policy, llm, memory) y los argumentos. Los tests usan "
                     "tools['nombre'](**args) y assert",
      params={"name": {"type": "string", "description": "nombre del plugin (identificador)"},
              "code": {"type": "string"}, "tests": {"type": "string"},
              "reason": {"type": "string", "description": "para qué sirve"},
              "override": {"type": "boolean", "description": "permitir sustituir una integrada"}},
      required=["name", "code", "tests"])
def create_tool(ctx, name, code, tests, reason="", override=False):
    if not name.isidentifier():
        return ToolResult(False, error="El nombre debe ser un identificador Python")
    if (ctx.registry.user_dir / f"{name}.py").exists():
        return ToolResult(False, error=f"El plugin '{name}' ya existe: usa update_tool")
    return _publish(ctx, name, code, tests, reason or "creación", override)


@tool("update_tool", "Mejora/corrige un plugin existente con nueva versión (se valida y se archiva la anterior)",
      params={"name": {"type": "string"}, "code": {"type": "string"}, "tests": {"type": "string"},
              "reason": {"type": "string"}, "override": {"type": "boolean"}},
      required=["name", "code", "reason"])
def update_tool(ctx, name, code, reason, tests=None, override=False):
    if not (ctx.registry.user_dir / f"{name}.py").exists():
        return ToolResult(False, error=f"No existe el plugin '{name}': usa create_tool")
    if tests is None:  # reutiliza los tests de la versión actual
        m = _manifest(ctx).get(name, {})
        tf = ctx.registry.user_dir / "_versions" / name / f"v{m.get('current', 0)}_tests.py"
        tests = tf.read_text(encoding="utf-8") if tf.exists() else ""
    return _publish(ctx, name, code, tests, reason, override)


@tool("rollback_tool", "Revierte un plugin a una versión anterior (por defecto, la previa)",
      params={"name": {"type": "string"}, "version": {"type": "integer"}}, required=["name"])
def rollback_tool(ctx, name, version=None):
    m = _manifest(ctx)
    if name not in m:
        return ToolResult(False, error=f"Plugin desconocido: {name}")
    entry = m[name]
    versions = sorted(v["v"] for v in entry["versions"])
    if version is None:
        older = [v for v in versions if v < entry["current"]]
        if not older:
            return ToolResult(False, error="No hay versión anterior")
        version = older[-1]
    src = ctx.registry.user_dir / "_versions" / name / f"v{version}.py"
    if not src.exists():
        return ToolResult(False, error=f"No existe la versión {version}")
    shutil.copy(src, ctx.registry.user_dir / f"{name}.py")
    entry["current"] = version
    _save_manifest(ctx, m)
    ctx.registry.refresh()
    return f"'{name}' revertido a v{version}"


@tool("delete_tool", "Desactiva un plugin propio (se conserva el historial; si sustituía a una integrada, la restaura)",
      params={"name": {"type": "string"}}, required=["name"])
def delete_tool(ctx, name):
    f = ctx.registry.user_dir / f"{name}.py"
    if not f.exists():
        return ToolResult(False, error=f"No existe el plugin '{name}'")
    f.rename(f.with_name(f"_disabled_{name}_{int(time.time())}.py"))
    m = _manifest(ctx)
    if name in m:
        m[name]["current"] = 0
        _save_manifest(ctx, m)
    ctx.registry.refresh()
    return f"Plugin '{name}' desactivado"


@tool("view_tool", "Muestra el código fuente de cualquier herramienta (integrada o plugin) y su historial",
      params={"name": {"type": "string", "description": "nombre de herramienta o de plugin"}}, required=["name"])
def view_tool(ctx, name):
    m = _manifest(ctx)
    if name in m:
        return {"source": (ctx.registry.user_dir / f"{name}.py").read_text(encoding="utf-8"), "history": m[name]}
    spec = ctx.registry.get(name)
    if not spec:
        return ToolResult(False, error=f"No existe '{name}'")
    try:
        src = Path(inspect.getsourcefile(spec.fn)).read_text(encoding="utf-8")  # type: ignore[arg-type]
    except Exception:
        src = inspect.getsource(spec.fn)
    return {"source": src[:12000], "origin": spec.source}


@tool("list_plugins", "Lista los plugins creados por el agente, sus versiones y errores de carga")
def list_plugins(ctx):
    return {"plugins": {k: {"current": v["current"], "tools": v.get("tools"),
                            "versions": [(x["v"], x["reason"]) for x in v["versions"]]}
                        for k, v in _manifest(ctx).items()},
            "load_errors": ctx.registry.load_errors}
