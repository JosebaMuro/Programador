"""Grafo de conocimiento del código del workspace.

Nodos: file, module, class, function, method.  Aristas: defines, imports, calls, inherits.
Python se analiza con ``ast`` (preciso); JS/TS/Kotlin/Java/C/C++/Go/Rust con
expresiones regulares (definiciones e imports). El agente lo usa para entender
proyectos grandes sin leer todos los ficheros: "¿quién llama a X?",
"¿qué afecta si cambio Y?", "resumen de la arquitectura".
"""
from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from pathlib import Path

IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist", ".codeforge", ".gradle"}
REGEX_LANGS = {
    ".js": [r"function\s+(\w+)", r"class\s+(\w+)", r"(?:const|let)\s+(\w+)\s*=\s*\(?.*?\)?\s*=>"],
    ".ts": [r"function\s+(\w+)", r"class\s+(\w+)", r"interface\s+(\w+)"],
    ".kt": [r"fun\s+(\w+)", r"class\s+(\w+)", r"object\s+(\w+)"],
    ".java": [r"class\s+(\w+)", r"(?:public|private|protected)\s+[\w<>\[\]]+\s+(\w+)\s*\("],
    ".go": [r"func\s+(?:\(.*?\)\s*)?(\w+)", r"type\s+(\w+)\s+struct"],
    ".rs": [r"fn\s+(\w+)", r"struct\s+(\w+)", r"impl\s+(\w+)"],
    ".c": [r"^\w[\w\s\*]+\s+(\w+)\s*\([^;]*$"], ".cpp": [r"class\s+(\w+)", r"^\w[\w\s\*:<>]+\s+(\w+)\s*\([^;]*$"],
}
IMPORT_RE = re.compile(r"""^\s*(?:import|from|#include|use)\s+["<]?([\w./:-]+)""", re.M)


class CodeGraph:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.nodes: dict[str, dict] = {}
        self.edges: list[tuple[str, str, str]] = []
        self._out: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self._in: dict[str, list[tuple[str, str]]] = defaultdict(list)

    # ---------------------------------------------------------------- construcción
    def _add_node(self, nid: str, kind: str, **attrs) -> None:
        self.nodes.setdefault(nid, {"kind": kind, **attrs})

    def _add_edge(self, a: str, rel: str, b: str) -> None:
        self.edges.append((a, rel, b))
        self._out[a].append((rel, b))
        self._in[b].append((rel, a))

    def build(self) -> "CodeGraph":
        self.nodes.clear(); self.edges.clear(); self._out.clear(); self._in.clear()
        from codeforge.verify import iter_files

        for f in sorted(iter_files(self.root)):
            if any(p in IGNORE_DIRS for p in f.relative_to(self.root).parts):
                continue
            rel = f.relative_to(self.root).as_posix()
            if f.suffix == ".py":
                self._index_python(f, rel)
            elif f.suffix in REGEX_LANGS:
                self._index_regex(f, rel)
        self._resolve_calls()
        return self

    def _index_python(self, f: Path, rel: str) -> None:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError as e:
            self._add_node(rel, "file", lang="python", error=f"SyntaxError: {e}")
            return
        self._add_node(rel, "file", lang="python", doc=(ast.get_docstring(tree) or "")[:200])
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self._add_edge(rel, "imports", "mod:" + a.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self._add_edge(rel, "imports", "mod:" + node.module)
        for top in tree.body:
            self._index_def(top, rel, rel)

    def _index_def(self, node: ast.AST, parent: str, rel: str) -> None:
        if isinstance(node, ast.ClassDef):
            nid = f"{rel}::{node.name}"
            self._add_node(nid, "class", file=rel, line=node.lineno, doc=(ast.get_docstring(node) or "")[:200])
            self._add_edge(parent, "defines", nid)
            for b in node.bases:
                if isinstance(b, ast.Name):
                    self._add_edge(nid, "inherits", "name:" + b.id)
            for child in node.body:
                self._index_def(child, nid, rel)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "method" if "::" in parent else "function"
            nid = f"{parent}.{node.name}" if "::" in parent else f"{rel}::{node.name}"
            args = [a.arg for a in node.args.args]
            self._add_node(nid, kind, file=rel, line=node.lineno, args=args,
                           doc=(ast.get_docstring(node) or "")[:200])
            self._add_edge(parent, "defines", nid)
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = sub.func
                    name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
                    if name:
                        self._add_edge(nid, "calls", "name:" + name)

    def _index_regex(self, f: Path, rel: str) -> None:
        text = f.read_text(encoding="utf-8", errors="replace")
        self._add_node(rel, "file", lang=f.suffix[1:])
        for m in IMPORT_RE.finditer(text):
            self._add_edge(rel, "imports", "mod:" + m.group(1))
        for pat in REGEX_LANGS[f.suffix]:
            for m in re.finditer(pat, text, re.M):
                line = text.count("\n", 0, m.start()) + 1
                nid = f"{rel}::{m.group(1)}"
                self._add_node(nid, "symbol", file=rel, line=line)
                self._add_edge(rel, "defines", nid)

    def _resolve_calls(self) -> None:
        """Convierte aristas a 'name:X' en aristas a definiciones reales cuando son únicas."""
        by_name: dict[str, list[str]] = defaultdict(list)
        for nid in self.nodes:
            if "::" in nid:
                by_name[nid.rsplit(".", 1)[-1].rsplit("::", 1)[-1]].append(nid)
        new_edges = []
        for a, rel, b in self.edges:
            if b.startswith("name:") and len(by_name.get(b[5:], [])) == 1:
                b = by_name[b[5:]][0]
            new_edges.append((a, rel, b))
        self.edges = []
        self._out.clear(); self._in.clear()
        for e in new_edges:
            self._add_edge(*e)

    # ---------------------------------------------------------------- consultas
    def find(self, name: str) -> list[str]:
        name_l = name.lower()
        return [n for n in self.nodes if name_l in n.lower()][:50]

    def callers(self, name: str) -> list[str]:
        out = set()
        for target in self.find(name) + ["name:" + name]:
            out |= {src for rel, src in self._in.get(target, []) if rel == "calls"}
        return sorted(out)

    def callees(self, name: str) -> list[str]:
        out = set()
        for src in self.find(name):
            out |= {dst for rel, dst in self._out.get(src, []) if rel == "calls"}
        return sorted(out)

    def impact(self, name: str, depth: int = 3) -> list[str]:
        """Todo lo que podría romperse (llamantes transitivos) si cambias ``name``."""
        frontier, seen = set(self.find(name)), set()
        for _ in range(depth):
            nxt = set()
            for n in frontier:
                for rel, src in self._in.get(n, []):
                    if rel in ("calls", "imports", "inherits") and src not in seen:
                        nxt.add(src)
            seen |= nxt
            frontier = nxt
        return sorted(seen)

    def summary(self, max_items: int = 60) -> str:
        files = [n for n, d in self.nodes.items() if d["kind"] == "file"]
        lines = [f"{len(files)} ficheros, {len(self.nodes)} nodos, {len(self.edges)} aristas"]
        for f in sorted(files)[:max_items]:
            defs = [b.split("::", 1)[1] for rel, b in self._out.get(f, []) if rel == "defines"]
            err = self.nodes[f].get("error")
            lines.append(f"- {f}: {', '.join(defs[:12])}{' …' if len(defs) > 12 else ''}"
                         + (f"  [!] {err}" if err else ""))
        return "\n".join(lines)

    def repo_map(self, max_chars: int = 3000) -> str:
        """Mapa del repositorio al estilo de aider: los ficheros más referenciados primero y, en cada
        uno, sus clases y funciones con argumentos y línea. Cabe en ``max_chars``."""
        files = [n for n, d in self.nodes.items() if d["kind"] == "file"]
        if not files:
            return ""
        score = {f: 0.0 for f in files}
        for a, rel, b in self.edges:  # cuántas veces se usa lo que define cada fichero (desde otro fichero)
            if rel == "calls" and "::" in b:
                fb = self.nodes.get(b, {}).get("file")
                if fb in score and self.nodes.get(a, {}).get("file") != fb:
                    score[fb] += 1
            elif rel == "imports" and b.startswith("mod:"):
                mod = b[4:].replace(".", "/")
                for f in files:
                    if f.rsplit(".", 1)[0].endswith(mod):
                        score[f] += 1
        for f in files:  # los tests y los ficheros de entrada pesan menos/más
            if "test" in f.lower():
                score[f] -= 0.5
            if Path(f).name in ("main.py", "app.py", "__main__.py", "index.js", "main.go", "main.rs"):
                score[f] += 0.5
        out, used = [], 0
        for f in sorted(files, key=lambda x: (-score[x], x)):
            defs = []
            for rel, b in self._out.get(f, []):
                if rel != "defines":
                    continue
                d = self.nodes.get(b, {})
                name = b.split("::", 1)[1]
                sig = f"{name}({', '.join(d['args'])})" if "args" in d else name
                defs.append(f"  {d.get('line', '?')}: {d['kind'][:5]} {sig}")
                for r2, m in self._out.get(b, []):  # métodos de las clases
                    if r2 == "defines":
                        md = self.nodes.get(m, {})
                        defs.append(f"      {md.get('line', '?')}: {m.rsplit('.', 1)[-1]}({', '.join(md.get('args', []))})")
            err = self.nodes[f].get("error")
            block = f"{f}" + (f"  [!] {err}" if err else "") + ("\n" + "\n".join(defs[:25]) if defs else "")
            if used + len(block) > max_chars:
                rest = len(files) - len(out)
                out.append(f"… y {rest} fichero(s) más (usa code_graph o list_dir)")
                break
            out.append(block)
            used += len(block) + 1
        return "\n".join(out)

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"nodes": self.nodes, "edges": self.edges}, ensure_ascii=False))
