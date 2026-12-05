"""Política de seguridad: qué puede hacer el agente y cuándo debe preguntar.

Niveles de alcance (scope) de cada acción:
  sandbox   -> contenedor/proceso limitado dentro del workspace (siempre permitido)
  workspace -> leer/escribir dentro del workspace (siempre permitido)
  host      -> sistema operativo anfitrión: comandos, ficheros fuera del workspace,
               ratón/teclado, apps, navegador. Depende de ``safety.mode``:
                 safe -> denegado | ask -> confirmación humana | auto -> permitido
Los patrones de ``deny_patterns`` se bloquean siempre, en cualquier modo.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable


class PermissionDenied(Exception):
    pass


def _default_confirm(question: str) -> bool:
    try:
        ans = input(f"\n[CodeForge] ⚠  {question}\n¿Permitir? [s/N]: ").strip().lower()
    except EOFError:
        return False
    return ans in ("s", "si", "sí", "y", "yes")


class Policy:
    def __init__(self, cfg: dict, workspace: Path, confirm: Callable[[str], bool] | None = None):
        self.mode = cfg.get("mode", "ask")
        self.deny = [re.compile(p, re.I) for p in cfg.get("deny_patterns", [])]
        self.workspace = workspace.resolve()
        self.confirm = confirm or _default_confirm
        self.session_grants: set[str] = set()

    def check_command(self, cmd: str, scope: str) -> None:
        for pat in self.deny:
            if pat.search(cmd):
                raise PermissionDenied(f"Comando bloqueado por política de seguridad: {pat.pattern}")
        if scope == "host":
            self.require_host(f"Ejecutar en el anfitrión: {cmd}")

    def in_workspace(self, path: str | Path) -> bool:
        try:
            Path(path).resolve().relative_to(self.workspace)
            return True
        except ValueError:
            return False

    def check_path(self, path: str | Path, write: bool) -> Path:
        p = Path(path)
        p = (self.workspace / p) if not p.is_absolute() else p
        p = p.resolve()
        if not self.in_workspace(p):
            self.require_host(f"{'Escribir' if write else 'Leer'} fuera del workspace: {p}")
        return p

    def require_host(self, description: str, grant_key: str | None = None) -> None:
        if self.mode == "auto":
            return
        if self.mode == "safe":
            raise PermissionDenied(f"Modo seguro: acción en el anfitrión no permitida ({description})")
        if grant_key and grant_key in self.session_grants:
            return
        if not self.confirm(description):
            raise PermissionDenied(f"El usuario denegó: {description}")
        if grant_key:
            self.session_grants.add(grant_key)
