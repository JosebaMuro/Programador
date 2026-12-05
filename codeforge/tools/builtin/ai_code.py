"""Biblioteca IA · análisis de código (8 herramientas, solo biblioteca estándar)."""
from __future__ import annotations

import ast
import difflib
import json
import re

from codeforge.tools.aikit import load_text
from codeforge.tools.base import ToolResult, tool

T = ["ia", "código"]
SRC = {"code": {"type": "string", "description": "código fuente (o usa path)"},
       "path": {"type": "string", "description": "fichero del workspace"}}


def _src(ctx, code, path):
    return load_text(ctx, code, path)


def _parse(src):
    try:
        return ast.parse(src)
    except SyntaxError as e:
        raise ValueError(f"error de sintaxis en la línea {e.lineno}: {e.msg}") from None


def _args(fn) -> str:
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args]
    if a.vararg:
        names.append("*" + a.vararg.arg)
    names += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        names.append("**" + a.kwarg.arg)
    return ", ".join(names)


@tool("python_ast_summary", "Resumen estructural de un módulo Python: imports, clases, métodos, funciones y constantes",
      params=SRC, tags=T)
def python_ast_summary(ctx, code=None, path=None):
    tree = _parse(_src(ctx, code, path))
    out = {"docstring": (ast.get_docstring(tree) or "")[:300], "imports": [], "classes": [], "functions": [], "constants": []}
    for n in tree.body:
        if isinstance(n, ast.Import):
            out["imports"] += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            out["imports"].append(f"{'.' * n.level}{n.module or ''}: {', '.join(a.name for a in n.names)}")
        elif isinstance(n, ast.ClassDef):
            out["classes"].append({"name": n.name, "line": n.lineno,
                                   "bases": [ast.unparse(b) for b in n.bases],
                                   "methods": [f"{m.name}({_args(m)})" for m in n.body
                                               if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]})
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out["functions"].append({"name": n.name, "line": n.lineno, "args": _args(n),
                                     "doc": (ast.get_docstring(n) or "").split("\n")[0][:120]})
        elif isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and t.id.isupper() for t in n.targets):
            out["constants"] += [t.id for t in n.targets]
    return out


def _complexity(node) -> int:
    c = 1
    for n in ast.walk(node):
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp, ast.ExceptHandler, ast.With,
                          ast.AsyncWith, ast.Assert, ast.comprehension)):
            c += 1
        elif isinstance(n, ast.BoolOp):
            c += len(n.values) - 1
        elif isinstance(n, ast.Match):
            c += len(n.cases)
    return c


@tool("code_complexity", "Complejidad ciclomática y longitud de cada función Python (detecta las que conviene refactorizar)",
      params={**SRC, "threshold": {"type": "integer", "description": "marca funciones con complejidad mayor"}}, tags=T)
def code_complexity(ctx, code=None, path=None, threshold=10):
    tree = _parse(_src(ctx, code, path))
    res = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cc = _complexity(n)
            res.append({"function": n.name, "line": n.lineno, "complexity": cc,
                        "lines": (n.end_lineno or n.lineno) - n.lineno + 1,
                        "rank": "A" if cc <= 5 else "B" if cc <= 10 else "C" if cc <= 20 else "D",
                        "refactor": cc > threshold})
    res.sort(key=lambda r: -r["complexity"])
    avg = round(sum(r["complexity"] for r in res) / len(res), 2) if res else 0
    return {"average": avg, "functions": res}


@tool("find_todos", "Busca TODO, FIXME, HACK, XXX y BUG en un fichero o carpeta del workspace",
      params={"path": {"type": "string"}, "tags": {"type": "array"}}, tags=T)
def find_todos(ctx, path=".", tags=None):
    root = ctx.policy.check_path(path, False)
    pat = re.compile(r"\b(" + "|".join(tags or ["TODO", "FIXME", "HACK", "XXX", "BUG"]) + r")\b[:\s]*(.*)")
    files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file() and p.stat().st_size < 2_000_000
                                            and not any(x.startswith(".") for x in p.relative_to(root).parts)]
    out = []
    for f in files[:3000]:
        try:
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="strict").splitlines(), 1):
                m = pat.search(line)
                if m:
                    out.append({"file": str(f.relative_to(ctx.workspace)) if ctx.workspace in f.parents else f.name,
                                "line": i, "tag": m.group(1), "text": m.group(2).strip()[:160]})
        except (UnicodeDecodeError, OSError):
            continue
    return out[:500] or "Sin marcas pendientes"


@tool("diff_text", "Diferencias entre dos textos o ficheros (diff unificado y % de similitud)",
      params={"a": {"type": "string"}, "b": {"type": "string"}, "path_a": {"type": "string"}, "path_b": {"type": "string"},
              "context": {"type": "integer"}}, tags=T)
def diff_text(ctx, a=None, b=None, path_a=None, path_b=None, context=3):
    ta, tb = load_text(ctx, a, path_a), load_text(ctx, b, path_b)
    d = "".join(difflib.unified_diff(ta.splitlines(True), tb.splitlines(True), path_a or "a", path_b or "b", n=context))
    return {"similarity": round(difflib.SequenceMatcher(None, ta, tb).ratio(), 4), "diff": d or "(idénticos)"}


@tool("format_json", "Valida y formatea JSON (bonito o compacto, con claves ordenadas); indica la línea del error",
      params={"text": {"type": "string"}, "path": {"type": "string"}, "compact": {"type": "boolean"},
              "sort_keys": {"type": "boolean"}, "out": {"type": "string"}}, tags=T)
def format_json(ctx, text=None, path=None, compact=False, sort_keys=False, out=None):
    raw = load_text(ctx, text, path)
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as e:
        return ToolResult(False, error=f"JSON inválido en línea {e.lineno}, columna {e.colno}: {e.msg}")
    res = json.dumps(obj, ensure_ascii=False, sort_keys=sort_keys,
                     **({"separators": (",", ":")} if compact else {"indent": 2}))
    if out:
        ctx.policy.check_path(out, True).write_text(res, encoding="utf-8")
        return f"Guardado en {out} ({len(res)} caracteres)"
    return res


@tool("extract_functions", "Extrae el código fuente de funciones o clases concretas de un fichero Python",
      params={**SRC, "names": {"type": "array", "description": "nombres (vacío = lista todas)"}}, tags=T)
def extract_functions(ctx, code=None, path=None, names=None):
    src = _src(ctx, code, path)
    tree = _parse(src)
    defs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if not names:
        return [f"{n.name} (línea {n.lineno})" for n in defs]
    return {n.name: ast.get_source_segment(src, n) for n in defs if n.name in set(names)} or "No encontradas"


@tool("regex_test", "Prueba una expresión regular sobre un texto: coincidencias, grupos y sustitución opcional",
      params={"pattern": {"type": "string"}, "text": {"type": "string"}, "flags": {"type": "string", "description": "i m s x"},
              "replace": {"type": "string"}}, required=["pattern", "text"], tags=T)
def regex_test(ctx, pattern, text, flags="", replace=None):
    f = 0
    for ch in flags.lower():
        f |= {"i": re.I, "m": re.M, "s": re.S, "x": re.X}.get(ch, 0)
    rx = re.compile(pattern, f)
    ms = [{"match": m.group(0), "span": list(m.span()), "groups": list(m.groups()), "named": m.groupdict()}
          for m in list(rx.finditer(text))[:200]]
    out = {"count": len(ms), "matches": ms}
    if replace is not None:
        out["replaced"] = rx.sub(replace, text)
    return out


@tool("docstring_stub", "Genera docstrings (estilo Google) para las funciones de un fichero Python que no los tienen",
      params={**SRC, "use_llm": {"type": "boolean", "description": "redactar la descripción con el modelo"}}, tags=T)
def docstring_stub(ctx, code=None, path=None, use_llm=False):
    src = _src(ctx, code, path)
    out = []
    for n in ast.walk(_parse(src)):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not ast.get_docstring(n):
            summary = "TODO: describir."
            if use_llm:
                body = ast.get_source_segment(src, n) or ""
                summary = ctx.llm.chat([{"role": "user", "content": "Describe en una frase en español qué hace esta "
                                         f"función:\n```python\n{body[:2500]}\n```"}], max_tokens=80).strip()
            args = [a.arg for a in n.args.args if a.arg not in ("self", "cls")]
            lines = [f'"""{summary}', ""]
            if args:
                lines.append("Args:")
                lines += [f"    {a}: " for a in args]
            ret = ast.unparse(n.returns) if n.returns else None
            if ret and ret != "None":
                lines += ["", "Returns:", f"    {ret}: "]
            lines.append('"""')
            out.append({"function": n.name, "line": n.lineno, "docstring": "\n".join(lines)})
    return out or "Todas las funciones tienen docstring"
