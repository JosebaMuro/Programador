"""Herramientas de ficheros (workspace; fuera de él requiere permiso de anfitrión)."""
from __future__ import annotations

import fnmatch
import re
import shutil
from pathlib import Path

from codeforge.tools.base import ToolResult, tool

SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".codeforge"}


READ_WINDOW = 400  # líneas por lectura si no se pide un rango (visor por ventanas, como SWE-agent)


@tool("read_file", "Lee un fichero de texto con números de línea (por ventanas de 400 líneas; usa start/end para "
                   "ver otra parte)",
      params={"path": {"type": "string"}, "start": {"type": "integer", "description": "línea inicial (1)"},
              "end": {"type": "integer", "description": "línea final incluida"}},
      required=["path"])
def read_file(ctx, path, start=1, end=None):
    p = ctx.policy.check_path(path, write=False)
    if p.is_dir():
        return ToolResult(False, error=f"{path} es un directorio: usa list_dir")
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(int(start or 1), 1)
    end = min(int(end), len(lines)) if end else min(len(lines), start + READ_WINDOW - 1)
    sel = lines[start - 1 : end]
    width = len(str(max(end, 1)))
    more = (f"\n… ({len(lines) - end} líneas más: read_file con start={end + 1})" if end < len(lines) else "")
    return f"{p.name} ({len(lines)} líneas, mostrando {start}-{end})\n" + "\n".join(
        f"{i:>{width}}| {l}" for i, l in enumerate(sel, start=start)) + more


def _diff(before: str, after: str, name: str, limit: int = 1500) -> str:
    import difflib

    d = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{name}", f"b/{name}", n=2))
    return d if len(d) <= limit else d[:limit] + "\n… (diff recortado)"


def _guarded_write(ctx, p: Path, before: str | None, after: str, what: str):
    """Escribe y comprueba la sintaxis. Si una edición rompe un fichero que estaba bien, NO se aplica
    (como el *linter guard* de SWE-agent) y se devuelve el error para que el modelo lo corrija."""
    from codeforge.verify import syntax_error

    err = syntax_error(p, after)
    if err and what != "write" and before is not None and syntax_error(p, before) is None:
        return ToolResult(False, error=f"La edición introduce un error de sintaxis en {p.name} y NO se ha aplicado:\n"
                                       f"{err}\nRevisa la sangría, comillas y paréntesis y vuelve a intentarlo.")
    if before is not None:
        ctx.backup(p)
    p.write_text(after, encoding="utf-8")
    ctx.touched_files.add(str(p))
    msg = f"{'Escrito' if what == 'write' else 'Editado'} {p} ({len(after.splitlines())} líneas)"
    if before is not None and what != "write":
        msg += "\n" + _diff(before, after, p.name)
    if err:
        msg += f"\n⚠ ATENCIÓN: el fichero tiene un error de sintaxis: {err}"
    return msg


@tool("write_file", "Crea o sobrescribe un fichero con el contenido completo",
      params={"path": {"type": "string"}, "content": {"type": "string"}}, required=["path", "content"])
def write_file(ctx, path, content):
    p = ctx.policy.check_path(path, write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    before = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
    return _guarded_write(ctx, p, before, content, "write")


def _fuzzy_replace(text: str, old: str, new: str) -> tuple[str | None, str]:
    """Busca ``old`` tolerando espacios finales y una sangría distinta (técnica de aider para los
    bloques SEARCH/REPLACE de modelos que no copian el texto exacto). Devuelve (texto nuevo, cómo)."""
    lines = text.splitlines(keepends=True)
    olds = [l.rstrip() for l in old.strip("\n").splitlines()]
    news = new.strip("\n").splitlines()
    if not olds or not any(olds):
        return None, ""
    n = len(olds)
    stripped = [l.rstrip() for l in lines]
    # 1) mismas líneas salvo espacios finales
    for i in range(len(lines) - n + 1):
        if stripped[i:i + n] == olds:
            return "".join(lines[:i]) + "\n".join(news) + ("\n" if news else "") + "".join(lines[i + n:]), "espacios finales"
    # 2) misma secuencia con otra sangría: se re-sangra el texto nuevo con la diferencia
    def ind(s: str) -> int:
        return len(s) - len(s.lstrip())

    core = [l.lstrip() for l in olds]
    hits = [i for i in range(len(lines) - n + 1) if [l.lstrip() for l in stripped[i:i + n]] == core]
    if len(hits) == 1:
        i = hits[0]
        first = next((k for k, l in enumerate(olds) if l.strip()), 0)
        delta = ind(stripped[i + first]) - ind(olds[first])
        fix = []
        for l in news:
            if not l.strip():
                fix.append("")
            elif delta >= 0:
                fix.append(" " * delta + l)
            else:
                fix.append(l[min(-delta, ind(l)):])
        return "".join(lines[:i]) + "\n".join(fix) + ("\n" if fix else "") + "".join(lines[i + n:]), "sangría ajustada"
    return None, ""


@tool("edit_file", "Reemplaza un fragmento de un fichero (old) por otro (new). old debe ser único; tolera "
                   "diferencias de sangría y espacios finales",
      params={"path": {"type": "string"}, "old": {"type": "string", "description": "texto a sustituir (copiado del fichero)"},
              "new": {"type": "string"}, "replace_all": {"type": "boolean"}},
      required=["path", "old", "new"])
def edit_file(ctx, path, old, new, replace_all=False):
    p = ctx.policy.check_path(path, write=True)
    if not p.is_file():
        return ToolResult(False, error=f"{path} no existe: créalo con write_file")
    text = p.read_text(encoding="utf-8")
    if not old:
        return ToolResult(False, error="old está vacío: para añadir al final usa edit_lines o write_file")
    n = text.count(old)
    how = ""
    if n == 0:
        out, how = _fuzzy_replace(text, old, new)
        if out is None:
            first = next((l.strip() for l in old.splitlines() if l.strip()), "")
            hint = [f"{i}: {l.strip()[:120]}" for i, l in enumerate(text.splitlines(), 1)
                    if first[:25] and first[:25] in l][:3]
            return ToolResult(False, error=f"Texto no encontrado en {path}. Líneas parecidas: {hint or 'ninguna'}. "
                                           "Lee el fichero con read_file y copia el fragmento exacto, o usa edit_lines.")
    elif n > 1 and not replace_all:
        lines = [i for i, l in enumerate(text.splitlines(), 1) if old.splitlines()[0] in l][:8]
        return ToolResult(False, error=f"El texto aparece {n} veces (líneas {lines}); amplía el contexto, usa "
                                       "edit_lines o replace_all=true")
    else:
        out = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    res = _guarded_write(ctx, p, text, out, "edit")
    if isinstance(res, str) and how:
        res += f"\n(coincidencia aproximada: {how})"
    return res


@tool("edit_lines", "Sustituye las líneas start..end (incluidas, numeradas como en read_file) por content. "
                    "Para insertar sin borrar usa end = start - 1; para añadir al final, start = nº de líneas + 1",
      params={"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"},
              "content": {"type": "string"}},
      required=["path", "start", "end", "content"])
def edit_lines(ctx, path, start, end, content):
    p = ctx.policy.check_path(path, write=True)
    if not p.is_file():
        return ToolResult(False, error=f"{path} no existe: créalo con write_file")
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()
    start, end = int(start), int(end)
    if start < 1 or start > len(lines) + 1 or end < start - 1 or end > len(lines):
        return ToolResult(False, error=f"Rango {start}-{end} fuera del fichero ({len(lines)} líneas)")
    new_lines = content.splitlines()
    out = "\n".join(lines[:start - 1] + new_lines + lines[end:]) + ("\n" if text.endswith("\n") or not text else "")
    return _guarded_write(ctx, p, text, out, "edit")


@tool("list_dir", "Lista el árbol de un directorio",
      params={"path": {"type": "string"}, "depth": {"type": "integer"}})
def list_dir(ctx, path=".", depth=2):
    root = ctx.policy.check_path(path, write=False)
    out = []

    def walk(d: Path, level: int):
        try:
            items = sorted(d.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        except PermissionError:
            return
        for it in items:
            if it.name in SKIP:
                continue
            out.append("  " * level + (f"{it.name}/" if it.is_dir() else f"{it.name} ({it.stat().st_size} B)"))
            if it.is_dir() and level + 1 < depth and len(out) < 800:
                walk(it, level + 1)
    walk(root, 0)
    return "\n".join(out) or "(vacío)"


@tool("search_code", "Busca una expresión regular en los ficheros (como grep -n)",
      params={"pattern": {"type": "string"}, "path": {"type": "string"},
              "glob": {"type": "string", "description": "p.ej. *.py"}}, required=["pattern"])
def search_code(ctx, pattern, path=".", glob="*"):
    root = ctx.policy.check_path(path, write=False)
    rx = re.compile(pattern)
    hits = []
    files = [root] if root.is_file() else root.rglob("*")
    for f in files:
        if not f.is_file() or any(s in f.parts for s in SKIP) or not fnmatch.fnmatch(f.name, glob):
            continue
        try:
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{f.relative_to(root) if root.is_dir() else f.name}:{i}: {line.strip()[:200]}")
                    if len(hits) >= 200:
                        return "\n".join(hits) + "\n… (truncado)"
        except OSError:
            continue
    return "\n".join(hits) or "Sin coincidencias"


@tool("delete_path", "Borra un fichero o directorio (se guarda copia en la papelera del workspace)",
      params={"path": {"type": "string"}}, required=["path"])
def delete_path(ctx, path):
    p = ctx.policy.check_path(path, write=True)
    trash = ctx.workspace / ".codeforge" / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    dest = trash / f"{p.name}.{int(__import__('time').time())}"
    shutil.move(str(p), str(dest))
    return f"Movido a la papelera: {dest}"


@tool("undo_file", "Restaura la última copia de seguridad de un fichero modificado por el agente",
      params={"path": {"type": "string"}}, required=["path"])
def undo_file(ctx, path):
    p = ctx.policy.check_path(path, write=True)
    return ctx.restore(p)
