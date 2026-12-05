"""Ejecutor de tests mínimo, compatible con lo básico de pytest, para cuando pytest no está instalado
(la app de Android no tiene pip). Se copia al workspace y se ejecuta con el Python del contenedor:

    python .codeforge/minitest.py [ruta]

Descubre ``test_*.py`` y ``*_test.py``; ejecuta funciones ``test_*`` (con ``assert`` normal y el argumento
``tmp_path``), clases ``Test*`` con métodos ``test_*`` y ``unittest.TestCase``. Incluye un ``pytest``
simulado con ``raises``, ``approx``, ``fixture``, ``mark.skip``/``skipif``/``parametrize``.
Salida y códigos como pytest: 0 todo bien, 1 fallos, 5 sin tests.
"""
import importlib.util
import inspect
import os
import sys
import tempfile
import traceback
import types
import unittest
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".codeforge"}


class _Skip(Exception):
    pass


def _make_pytest():
    m = types.ModuleType("pytest")

    class raises:
        def __init__(self, exc, match=None):
            self.exc, self.match, self.value = exc, match, None

        def __enter__(self):
            return self

        def __exit__(self, t, v, tb):
            if t is None:
                raise AssertionError(f"no se lanzó {self.exc}")
            if not issubclass(t, self.exc):
                return False
            if self.match:
                import re

                assert re.search(self.match, str(v)), f"'{v}' no coincide con '{self.match}'"
            self.value = v
            return True

    def approx(x, rel=1e-6, abs=1e-12):  # noqa: A002
        import builtins

        class A:
            def __eq__(self, o):
                return builtins.abs(o - x) <= max(rel * builtins.abs(x), abs)

            def __repr__(self):
                return f"approx({x})"
        return A()

    def fixture(fn=None, **_):
        return fn if fn else (lambda f: f)

    def skip(reason=""):
        raise _Skip(reason)

    def _mark_skipif(cond, reason=""):
        def deco(f):
            f._mt_skip = reason if cond else None
            return f
        return deco

    def _mark_parametrize(names, values):
        def deco(f):
            f._mt_params = ([n.strip() for n in names.split(",")] if isinstance(names, str) else list(names), values)
            return f
        return deco

    mark = types.SimpleNamespace(skip=lambda reason="": _mark_skipif(True, reason),
                                 skipif=_mark_skipif, parametrize=_mark_parametrize)
    m.raises, m.approx, m.fixture, m.skip, m.mark = raises, approx, fixture, skip, mark
    return m


def _fixtures(fn, fixtures):
    kwargs = {}
    for name in inspect.signature(fn).parameters:
        if name == "tmp_path":
            kwargs[name] = Path(tempfile.mkdtemp())
        elif name in fixtures:
            kwargs[name] = fixtures[name]()
    return kwargs


def _cases(mod):
    fixtures = {n: f for n, f in vars(mod).items() if callable(f) and not n.startswith("test")}
    for name, obj in vars(mod).items():
        if name.startswith("test") and inspect.isfunction(obj):
            params = getattr(obj, "_mt_params", None)
            if params:
                for vals in params[1]:
                    vals = vals if isinstance(vals, (tuple, list)) and len(params[0]) > 1 else (vals,)
                    yield f"{name}{list(vals)}", obj, dict(zip(params[0], vals)), fixtures
            else:
                yield name, obj, None, fixtures
        elif inspect.isclass(obj) and name.startswith("Test") and not issubclass(obj, unittest.TestCase):
            for mname, meth in vars(obj).items():
                if mname.startswith("test") and callable(meth):
                    yield f"{name}.{mname}", (obj, mname), None, fixtures


def main(argv):
    root = Path(argv[1] if len(argv) > 1 else ".").resolve()
    sys.modules["pytest"] = _make_pytest()  # solo se usa cuando pytest no está instalado
    files = [root] if root.is_file() else sorted(
        p for p in root.rglob("*.py") if (p.name.startswith("test_") or p.name.endswith("_test.py"))
        and not (set(p.relative_to(root).parts) & SKIP_DIRS))
    passed = failed = skipped = 0
    for f in files:
        sys.path.insert(0, str(f.parent))
        os.chdir(str(root if root.is_dir() else root.parent))
        try:
            spec = importlib.util.spec_from_file_location(f.stem, f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:
            failed += 1
            print(f"ERROR al importar {f.name}\n{traceback.format_exc(limit=3)}")
            continue
        for name, obj, params, fixtures in _cases(mod):
            try:
                if isinstance(obj, tuple):
                    inst = obj[0]()
                    getattr(inst, "setup_method", lambda *a: None)(None)
                    meth = getattr(inst, obj[1])
                    meth(**_fixtures(meth, fixtures))
                else:
                    if getattr(obj, "_mt_skip", None):
                        raise _Skip(obj._mt_skip)
                    kw = _fixtures(obj, fixtures)
                    kw.update(params or {})
                    obj(**kw)
                passed += 1
            except _Skip:
                skipped += 1
            except Exception:
                failed += 1
                print(f"FALLO {f.name}::{name}\n{traceback.format_exc(limit=4)}")
        suite = unittest.defaultTestLoader.loadTestsFromModule(mod)
        if suite.countTestCases():
            r = unittest.TextTestRunner(stream=sys.stdout, verbosity=0).run(suite)
            failed += len(r.failures) + len(r.errors)
            skipped += len(r.skipped)
            passed += r.testsRun - len(r.failures) - len(r.errors) - len(r.skipped)
        sys.path.remove(str(f.parent))
    total = passed + failed + skipped
    print(f"{passed} passed, {failed} failed, {skipped} skipped (minitest: pytest no está instalado)")
    return 5 if total == 0 else (1 if failed else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
