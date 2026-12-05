"""Validador aislado de herramientas nuevas (se ejecuta en un subproceso).

Uso: python -m codeforge.tools.validate <plugin.py> <tests.py> <workspace_tmp>

Carga el plugin, comprueba que define herramientas válidas y ejecuta el código
de test con un contexto mínimo. Los tests llaman a ``tools["nombre"](**args)`` y
usan ``assert``. Imprime un JSON con el resultado en la última línea.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from pathlib import Path


class _AutoPolicy:
    def __init__(self, ws: Path):
        self.workspace = ws

    def check_path(self, path, write=False):
        p = Path(path)
        return (self.workspace / p).resolve() if not p.is_absolute() else p

    def check_command(self, cmd, scope):
        pass

    def require_host(self, *a, **k):
        raise PermissionError("Las pruebas de herramientas no pueden actuar sobre el anfitrión")


class _Ctx:
    def __init__(self, ws: Path):
        from codeforge.sandbox import Sandbox

        self.workspace = ws
        self.policy = _AutoPolicy(ws)
        self.sandbox = Sandbox({"mode": "auto", "timeout": 60, "python_env": False}, ws)
        self.extras: dict = {}
        self.cleanup: list = []
        self.touched_files: set = set()
        self.cfg = {}
        self.llm = None
        self.memory = None
        self.ask = None

    def backup(self, p):
        pass


def main() -> None:
    plugin, tests, ws = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    ws.mkdir(parents=True, exist_ok=True)
    result = {"ok": False, "tools": [], "error": ""}
    try:
        spec = importlib.util.spec_from_file_location("cf_candidate", plugin)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        ctx = _Ctx(ws)
        found = {}
        for name in dir(mod):
            obj = getattr(mod, name)
            meta = getattr(obj, "_cf_tool", None)
            if meta:
                if not meta["description"] or not meta["name"].isidentifier():
                    raise ValueError(f"Metadatos inválidos en {name}: nombre identificador y descripción obligatorios")
                found[meta["name"]] = (lambda f: (lambda **kw: f(ctx, **kw)))(obj)
        if not found:
            raise ValueError("El plugin no define ninguna función decorada con @tool")
        result["tools"] = sorted(found)
        code = tests.read_text(encoding="utf-8") if tests.exists() else ""
        if code.strip():
            exec(compile(code, "tests", "exec"), {"tools": found, "ctx": ctx, "Path": Path})
        result["ok"] = True
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}\n" + traceback.format_exc(limit=5)[-2000:]
    print("\n" + json.dumps(result))


if __name__ == "__main__":
    main()
