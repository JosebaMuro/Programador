"""Sistema modular de herramientas con recarga en caliente.

Una herramienta es una función decorada con ``@tool``. El registro descubre:
  1. herramientas integradas (paquete ``codeforge.tools.builtin``)
  2. plugins de usuario/agente en ``tools.user_dir`` (``*.py``), que el propio
     agente crea y actualiza mediante el "toolsmith".
Si un plugin cambia en disco, se recarga automáticamente antes del siguiente uso.

Ejemplo de plugin::

    from codeforge.tools.base import tool

    @tool("contar_lineas", "Cuenta las líneas de un fichero del workspace",
          params={"path": {"type": "string", "description": "ruta relativa"}},
          required=["path"])
    def contar_lineas(ctx, path):
        return len(ctx.policy.check_path(path, write=False).read_text().splitlines())
"""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import pkgutil
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


# herramientas que necesitan internet (se desactivan con ``offline: true``)
NETWORK_TOOLS = {"web_search", "fetch_url", "download_file", "browser", "install_package", "download_model"}


@dataclass
class ToolSpec:
    name: str
    description: str
    params: dict[str, dict]
    required: list[str]
    scope: str  # sandbox | workspace | host
    fn: Callable
    version: str = "1"
    source: str = "builtin"
    tags: list[str] = field(default_factory=list)

    def signature(self) -> str:
        ps = []
        for k, v in self.params.items():
            opt = "" if k in self.required else "?"
            t = v.get("type", "any")
            ps.append(f"{k}{opt}: {'|'.join(t) if isinstance(t, list) else t}")
        return f"{self.name}({', '.join(ps)})"

    def describe(self) -> str:
        details = "; ".join(f"{k}: {v.get('description', '')}" for k, v in self.params.items() if v.get("description"))
        return f"- {self.signature()} [{self.scope}] — {self.description}" + (f" ({details})" if details else "")


@dataclass
class ToolResult:
    ok: bool
    output: Any = None
    error: str = ""
    images: list[str] = field(default_factory=list)  # rutas de imágenes para el modelo de visión
    duration: float = 0.0

    def as_text(self, limit: int = 6000) -> str:
        if not self.ok:
            body = f"ERROR: {self.error}"
        elif isinstance(self.output, str):
            body = self.output
        else:
            try:
                body = json.dumps(self.output, ensure_ascii=False, indent=1, default=str)
            except Exception:
                body = repr(self.output)
        if len(body) > limit:
            half = limit // 2
            body = body[:half] + f"\n…[{len(body) - limit} caracteres omitidos]…\n" + body[-half:]
        if self.images:
            body += f"\n[imágenes adjuntas: {', '.join(self.images)}]"
        return body


def tool(name: str, description: str, params: dict[str, dict] | None = None,
         required: list[str] | None = None, scope: str = "workspace", version: str = "1",
         tags: list[str] | None = None):
    """Decorador que marca una función ``fn(ctx, **args)`` como herramienta."""

    def deco(fn: Callable) -> Callable:
        fn._cf_tool = dict(name=name, description=description, params=params or {},  # type: ignore[attr-defined]
                           required=required or [], scope=scope, version=version, tags=tags or [])
        return fn
    return deco


class ToolRegistry:
    def __init__(self, user_dir: Path, auto_reload: bool = True):
        self.tools: dict[str, ToolSpec] = {}
        self.user_dir = Path(user_dir)
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self.auto_reload = auto_reload
        self._mtimes: dict[Path, float] = {}
        self.load_errors: dict[str, str] = {}
        self.builtin_specs: dict[str, ToolSpec] = {}

    # ---------------------------------------------------------------- carga
    def _collect(self, module, source: str) -> list[str]:
        names = []
        for _, obj in inspect.getmembers(module):
            meta = getattr(obj, "_cf_tool", None)
            if meta and callable(obj):
                spec = ToolSpec(fn=obj, source=source, **meta)
                self.tools[spec.name] = spec
                names.append(spec.name)
        return names

    def load_builtin(self) -> None:
        from codeforge.tools import builtin

        for info in pkgutil.iter_modules(builtin.__path__):
            mod = importlib.import_module(f"codeforge.tools.builtin.{info.name}")
            self._collect(mod, "builtin")
        self.builtin_specs = {n: s for n, s in self.tools.items() if s.source == "builtin"}

    def _remove_source(self, source: str) -> None:
        """Quita las herramientas de un plugin; si sustituían a una integrada, la restaura."""
        for n in [n for n, s in self.tools.items() if s.source == source]:
            del self.tools[n]
            if n in self.builtin_specs:
                self.tools[n] = self.builtin_specs[n]

    def load_file(self, path: Path) -> list[str]:
        path = Path(path)
        modname = f"codeforge_user_tools.{path.stem}"
        self._remove_source(str(path))  # elimina la versión anterior de ese fichero
        spec = importlib.util.spec_from_file_location(modname, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"No se puede cargar {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[modname] = module
        spec.loader.exec_module(module)
        self._mtimes[path] = path.stat().st_mtime
        return self._collect(module, str(path))

    def load_user(self) -> None:
        for f in sorted(self.user_dir.glob("*.py")):
            if f.name.startswith("_"):
                continue
            try:
                self.load_file(f)
                self.load_errors.pop(f.name, None)
            except Exception:
                self.load_errors[f.name] = traceback.format_exc(limit=3)

    def load_all(self) -> "ToolRegistry":
        self.load_builtin()
        self.load_user()
        return self

    def refresh(self) -> list[str]:
        """Recarga plugins nuevos/modificados/eliminados. Devuelve ficheros recargados."""
        changed = []
        present = {f for f in self.user_dir.glob("*.py") if not f.name.startswith("_")}
        for f in present:
            if self._mtimes.get(f) != f.stat().st_mtime:
                try:
                    self.load_file(f)
                    self.load_errors.pop(f.name, None)
                except Exception:
                    self.load_errors[f.name] = traceback.format_exc(limit=3)
                changed.append(f.name)
        for f in list(self._mtimes):
            if f not in present:
                self._remove_source(str(f))
                del self._mtimes[f]
                changed.append(f.name)
        return changed

    # ---------------------------------------------------------------- uso
    def get(self, name: str) -> ToolSpec | None:
        if self.auto_reload:
            self.refresh()
        return self.tools.get(name)

    def catalog(self, stats: dict[str, dict] | None = None, specs=None) -> str:
        lines = []
        for spec in sorted(self.tools.values() if specs is None else specs, key=lambda s: (s.source != "builtin", s.name)):
            line = spec.describe()
            st = (stats or {}).get(spec.name)
            if st and st["ok"] + st["fail"] >= 3:
                rate = st["ok"] / (st["ok"] + st["fail"])
                line += f" [fiabilidad {rate:.0%}]"
            if spec.source != "builtin":
                line += f" [plugin v{spec.version}]"
            lines.append(line)
        return "\n".join(lines)

    def catalog_compact(self, specs=None) -> str:
        """Catálogo mínimo (firma y primera frase) para modelos con poco contexto."""
        return "\n".join(f"- {s.signature()} — {s.description.split('.')[0][:70]}"
                         for s in sorted(self.tools.values() if specs is None else specs, key=lambda s: s.name))

    def call(self, name: str, ctx: Any, args: dict) -> ToolResult:
        spec = self.get(name)
        if spec is None:
            close = [n for n in self.tools if name.lower() in n.lower() or n.lower() in name.lower()]
            return ToolResult(False, error=f"Herramienta '{name}' no existe. ¿Quizás: {close[:5]}?")
        cfg = getattr(ctx, "cfg", None)
        if name in NETWORK_TOOLS and cfg is not None and hasattr(cfg, "get_path") and cfg.get_path("offline", False):
            return ToolResult(False, error=f"Modo sin conexión (offline: true): '{name}' usa internet y está "
                                           "desactivada. Resuélvelo con lo que hay en el equipo.")
        missing = [r for r in spec.required if r not in args]
        if missing:
            return ToolResult(False, error=f"Faltan argumentos obligatorios: {missing}. Firma: {spec.signature()}")
        unknown = [k for k in args if k not in spec.params]
        if unknown and not any(p.kind == p.VAR_KEYWORD for p in inspect.signature(spec.fn).parameters.values()):
            args = {k: v for k, v in args.items() if k in spec.params}
        t0 = time.time()
        try:
            if spec.scope == "host":
                ctx.policy.require_host(f"Herramienta de sistema '{name}' con {json.dumps(args, ensure_ascii=False)[:300]}",
                                        grant_key=None if name in ("run_shell", "host_shell") else f"tool:{name}")
            out = spec.fn(ctx, **args)
            res = out if isinstance(out, ToolResult) else ToolResult(True, out)
        except Exception as e:
            tb = traceback.format_exc(limit=4)
            res = ToolResult(False, error=f"{type(e).__name__}: {e}\n{tb[-1500:]}")
        res.duration = round(time.time() - t0, 3)
        return res
