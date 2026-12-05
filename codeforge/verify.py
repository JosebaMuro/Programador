"""Verificación con evidencia: lo que el agente dice haber hecho se comprueba de verdad.

Antes de aceptar ``finish`` (y antes de preguntar al propio modelo si ha terminado) se ejecutan
comprobaciones deterministas, como hacen SWE-agent y OpenHands al exigir que los tests pasen:

1. **Trabajo real**: una tarea que pide crear o cambiar algo no se da por terminada si no se ha
   modificado ningún fichero ni ejecutado nada con éxito.
2. **Ficheros pedidos**: los nombres de fichero que aparecen en el objetivo (``fizzbuzz.py``,
   ``index.html``…) deben existir en el workspace.
3. **Sintaxis** de cada fichero cambiado: Python (``compile``), JSON, YAML, TOML, shell (``bash -n``),
   JavaScript (``node --check``) si hay Node.
4. **Tests del proyecto**, detectando el ecosistema: pytest/unittest, ``npm test``, ``go test``,
   ``cargo test``. Si el objetivo pide tests y no hay ninguno, es un fallo.

Solo si todo esto pasa se consulta al modelo como revisor. El resultado dice qué evidencia hubo
(``evidence``), que se usa para decidir si lo aprendido merece guardarse.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".codeforge", ".pytest_cache", "dist", "build",
             "target", ".mypy_cache", ".ruff_cache"}
_FILE_RE = re.compile(r"(?<![\w/.-])((?:[\w-]+/)*[\w-]+\.(?:py|js|mjs|ts|tsx|jsx|html|css|json|ya?ml|toml|md|txt|sh|"
                      r"go|rs|java|kt|c|cc|cpp|h|hpp|rb|php|sql|csv|ini|cfg|xml|svg))\b", re.I)
_CHANGE_WORDS = re.compile(r"\b(crea|crear|escrib|añad|agreg|implement|arregl|corrig|modific|cambi|refactor|"
                           r"genera|program|desarroll|haz|hacer|construy|instal|actualiz|elimin|borr|renombr|migr|"
                           r"create|write|add|implement|fix|change|build|make|update|remove|refactor)", re.I)
_TEST_WORDS = re.compile(r"\b(tests?|pruebas?|pytest|unittest|jest|vitest)\b", re.I)
_QUESTION_RE = re.compile(r"^\s*(¿|qué|que |cómo|como |cuál|cual|por qué|explica|explícame|dime|what|how|why|explain)",
                          re.I)


def iter_files(root: Path):
    """Ficheros del proyecto (sin entornos virtuales, dependencias ni metadatos)."""
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            items = list(d.iterdir())
        except OSError:
            continue
        for it in items:
            if it.is_dir():
                if it.name not in SKIP_DIRS and not (it / "pyvenv.cfg").exists():
                    stack.append(it)
            elif it.is_file():
                yield it


def snapshot(root: Path) -> dict[str, tuple[float, int]]:
    """Estado (mtime, tamaño) de cada fichero, para saber luego qué cambió aunque fuera con run_shell."""
    out = {}
    for f in iter_files(root):
        try:
            st = f.stat()
            out[str(f)] = (st.st_mtime, st.st_size)
        except OSError:
            pass
    return out


def changed_files(root: Path, before: dict) -> list[Path]:
    now = snapshot(root)
    return [Path(p) for p, sig in now.items() if before.get(p) != sig]


def wanted_files(goal: str) -> list[str]:
    """Ficheros que el objetivo nombra explícitamente."""
    seen = []
    for m in _FILE_RE.findall(goal):
        if m.lower() not in (s.lower() for s in seen) and not m.lower().startswith(("http", "www")):
            seen.append(m)
    return seen


def is_question(goal: str) -> bool:
    return bool(_QUESTION_RE.search(goal)) and not _CHANGE_WORDS.search(goal)


def syntax_error(path: Path, text: str | None = None) -> str | None:
    """Error de sintaxis de un fichero (o de ``text`` como si fuera ese fichero), o None si está bien
    o no se sabe comprobar."""
    import tempfile

    suf = path.suffix.lower()
    try:
        if text is None:
            text = path.read_text(encoding="utf-8")
        if suf == ".py":
            compile(text, str(path), "exec")
        elif suf == ".json":
            json.loads(text or "null")
        elif suf in (".yaml", ".yml"):
            import yaml

            list(yaml.safe_load_all(text))
        elif suf == ".toml":
            import tomllib

            tomllib.loads(text)
        elif (suf == ".sh" and shutil.which("bash")) or (suf in (".js", ".mjs", ".cjs") and shutil.which("node")):
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / ("x" + suf)
                f.write_text(text, encoding="utf-8")
                cmd = ["bash", "-n", str(f)] if suf == ".sh" else ["node", "--check", str(f)]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if r.returncode:
                    return r.stderr.strip().replace(str(f), path.name)[-600:]
    except SyntaxError as e:
        return f"línea {e.lineno}: {e.msg}" + (f"\n    {e.text.rstrip()}" if e.text else "")
    except (UnicodeDecodeError, OSError):
        return None
    except subprocess.TimeoutExpired:
        return None
    except Exception as e:  # noqa: BLE001 - json/yaml/toml
        return f"{type(e).__name__}: {str(e)[:400]}"
    return None


def detect_tests(root: Path) -> list[tuple[str, str]]:
    """(ecosistema, comando) de los tests del proyecto. El comando de Python lo pone el sandbox."""
    found = []
    files = list(iter_files(root))
    names = {f.name for f in files}
    if any(re.match(r"(test_.*|.*_test)\.py$", f.name) for f in files):
        found.append(("python", "{py} -m pytest -q -x"))
    pkg = root / "package.json"
    if pkg.exists():
        try:
            script = (json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}).get("test", "")
        except ValueError:
            script = ""
        if script and "no test specified" not in script:
            found.append(("node", "npm test --silent"))
    if "go.mod" in names and any(f.name.endswith("_test.go") for f in files):
        found.append(("go", "go test ./..."))
    if (root / "Cargo.toml").exists():
        found.append(("rust", "cargo test -q"))
    return found


def wants_tests(goal: str) -> bool:
    return bool(_TEST_WORDS.search(goal))


def check(ctx, goal: str, history: list, before: dict, run_tests: bool = True) -> dict:
    """Comprobaciones deterministas. Devuelve {problems: [...], evidence: [...], changed: [...]}."""
    root = ctx.workspace
    problems, evidence = [], []
    changed = [p for p in changed_files(root, before) if p.exists()]
    rel = lambda p: str(Path(p).relative_to(root)) if ctx.policy.in_workspace(p) else str(p)  # noqa: E731
    actions_ok = [h for h in history if h.get("ok") and h.get("action") not in ("finish", "__invalid__")]

    if not is_question(goal):
        if not changed and not actions_ok and _CHANGE_WORDS.search(goal):
            problems.append("No has hecho nada todavía: no hay ficheros nuevos o cambiados ni acciones con éxito. "
                            "Haz el trabajo con las herramientas antes de usar finish.")
        for name in wanted_files(goal):
            hits = [f for f in iter_files(root) if str(f).replace("\\", "/").lower().endswith("/" + name.lower())]
            if hits:
                evidence.append(f"existe {name}")
            elif _CHANGE_WORDS.search(goal):
                problems.append(f"El objetivo menciona «{name}» pero ese fichero no existe en el workspace.")

    for p in changed:
        err = syntax_error(p)
        if err:
            problems.append(f"Error de sintaxis en {rel(p)}: {err}")
    if changed:
        evidence.append(f"{len(changed)} fichero(s) cambiados: " + ", ".join(rel(p) for p in changed[:10]))

    suites = detect_tests(root)
    if wants_tests(goal) and not suites and not is_question(goal):
        problems.append("El objetivo pide tests pero no hay ninguno en el proyecto (crea test_*.py, *_test.go, "
                        "o un script \"test\" en package.json).")
    if run_tests and not problems:
        for eco, cmd in suites:
            if eco == "python":
                r = ctx.registry.call("run_tests", ctx, {"path": "."})
                ok, out = r.ok, (r.output or r.error or "")
            else:
                if eco in ("go", "rust", "node") and not shutil.which(cmd.split()[0]):
                    continue
                res = ctx.sandbox.run(cmd, timeout=600)
                ok, out = res["returncode"] == 0, (res["stdout"] + "\n" + res["stderr"])
            if ok:
                evidence.append(f"tests {eco} superados")
            else:
                problems.append(f"Tests {eco} fallando:\n{str(out)[-2000:]}")
    return {"problems": problems, "evidence": evidence, "changed": [rel(p) for p in changed]}
