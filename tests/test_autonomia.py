"""Bucle autónomo 1.7: verificación con evidencia, edición tolerante, detector de bucles, mapa del
repositorio, garantía de inferencia local y modo sin conexión (LLM simulado, sin modelo)."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from codeforge.agent import Agent, Context
from codeforge.codegraph import CodeGraph
from codeforge.config import Config
from codeforge.llm import MockLLM, check_local
from codeforge.stuck import detect

PLAN = {"analysis": "a", "steps": ["escribir", "probar"], "success_criteria": ["los tests pasan"]}
GOOD = "def fizzbuzz(n):\n    return 'FizzBuzz' if n % 15 == 0 else 'Fizz' if n % 3 == 0 else 'Buzz' if n % 5 == 0 else str(n)\n"
TEST = "from fizzbuzz import fizzbuzz\n\ndef test_fb():\n    assert fizzbuzz(15) == 'FizzBuzz'\n    assert fizzbuzz(4) == '4'\n"


def make_ctx(tmp_path, script, **extra):
    over = {"llm": {"backend": "mock"}, "safety": {"mode": "auto"}, "sandbox": {"mode": "local", "timeout": 60},
            "workspace": {"root": str(tmp_path / "ws")}, "memory": {"db": str(tmp_path / "mem.db")},
            "tools": {"user_dir": str(tmp_path / "plugins")}}
    over.update(extra)
    return Context(Config.load(tmp_path / "no.yaml", over), MockLLM(script), ask=None)


def test_finish_without_work_is_rejected_then_real_work_passes(tmp_path):
    """El fallo visto con un modelo real pequeño: decía «terminado» sin crear nada y se aceptaba."""
    script = [PLAN,
              {"thought": "ya está", "action": "finish", "args": {"answer": "fizzbuzz.py"}},
              {"thought": "escribo", "action": "write_file", "args": {"path": "fizzbuzz.py", "content": GOOD}},
              {"thought": "test", "action": "write_file", "args": {"path": "test_fizzbuzz.py", "content": TEST}},
              {"thought": "pruebo", "action": "run_tests", "args": {}},
              {"thought": "listo", "action": "finish", "args": {"answer": "hecho"}},
              {"complete": True, "missing": ""},
              {"summary": "ok", "lessons": ["Crear el test junto al módulo y ejecutarlo antes de terminar"],
               "skill": {"name": "modulo_con_tests", "description": "módulo + pytest", "steps": ["write", "test"]}}]
    ctx = make_ctx(tmp_path, script)
    events = []
    st = Agent(ctx, on_event=lambda k, d: events.append((k, d))).run(
        "Crea fizzbuzz.py con una función fizzbuzz(n) y un test test_fizzbuzz.py con pytest")
    verifs = [d for k, d in events if k == "verify"]
    assert not verifs[0]["ok"] and "No has hecho nada" in verifs[0]["feedback"]
    assert verifs[-1]["ok"] and any("tests python superados" in e for e in verifs[-1]["evidence"])
    assert st["status"] == "done", st
    assert ctx.memory.search_skills("módulo pytest")  # aprendido solo con evidencia real
    ctx.close()


def test_failing_tests_block_finish(tmp_path):
    bad = GOOD.replace("'FizzBuzz' if", "'Fizz' if")
    script = [PLAN,
              {"thought": "w", "action": "write_file", "args": {"path": "fizzbuzz.py", "content": bad}},
              {"thought": "t", "action": "write_file", "args": {"path": "test_fizzbuzz.py", "content": TEST}},
              {"thought": "fin", "action": "finish", "args": {"answer": "hecho"}},
              {"thought": "corrijo", "action": "write_file", "args": {"path": "fizzbuzz.py", "content": GOOD}},
              {"thought": "fin", "action": "finish", "args": {"answer": "hecho"}},
              {"complete": True, "missing": ""},
              {"summary": "ok", "lessons": [], "skill": None}]
    ctx = make_ctx(tmp_path, script)
    events = []
    st = Agent(ctx, on_event=lambda k, d: events.append((k, d))).run("arregla fizzbuzz.py para que pasen los tests")
    first = [d for k, d in events if k == "verify"][0]
    assert not first["ok"] and "Tests python fallando" in first["feedback"]
    assert st["status"] == "done"
    ctx.close()


def test_missing_named_file_and_missing_tests(tmp_path):
    from codeforge import verify

    ctx = make_ctx(tmp_path, [])
    before = verify.snapshot(ctx.workspace)
    (ctx.workspace / "otro.py").write_text("x = 1\n")
    r = verify.check(ctx, "crea app.py con tests", [{"action": "write_file", "ok": True}], before)
    assert any("app.py" in p for p in r["problems"])
    assert any("pide tests" in p for p in r["problems"])
    (ctx.workspace / "roto.json").write_text("{malo")
    r = verify.check(ctx, "crea roto.json", [], before)
    assert any("sintaxis en roto.json" in p for p in r["problems"])
    assert verify.check(ctx, "¿qué hace otro.py?", [], verify.snapshot(ctx.workspace))["problems"] == []
    ctx.close()


def test_fuzzy_edit_lint_guard_and_edit_lines(tmp_path):
    ctx = make_ctx(tmp_path, [])
    reg = ctx.registry
    f = ctx.workspace / "m.py"
    f.write_text("class A:\n    def f(self):\n        return 1\n")
    # el modelo copia el fragmento sin sangría: se encuentra y se re-sangra
    r = reg.call("edit_file", ctx, {"path": "m.py", "old": "def f(self):\n    return 1", "new": "def f(self):\n    return 2"})
    assert r.ok, r.error
    assert "        return 2" in f.read_text() and "sangría" in r.output
    # una edición que rompe la sintaxis no se aplica
    r = reg.call("edit_file", ctx, {"path": "m.py", "old": "return 2", "new": "return (2"})
    assert not r.ok and "NO se ha aplicado" in r.error and "return 2" in f.read_text()
    # edición por líneas, con diff en el resultado
    r = reg.call("edit_lines", ctx, {"path": "m.py", "start": 4, "end": 3, "content": "\nB = A()"})
    assert r.ok and f.read_text().endswith("B = A()\n") and "+B = A()" in r.output
    # lectura por ventanas
    (ctx.workspace / "big.txt").write_text("\n".join(map(str, range(1000))))
    out = reg.call("read_file", ctx, {"path": "big.txt"}).output
    assert "mostrando 1-400" in out and "start=401" in out
    ctx.close()


def test_stuck_detector_patterns():
    same = {"action": "read_file", "args": {"path": "a"}, "ok": True, "result": "x"}
    assert "3 veces" in detect([same, same, same])
    a = {"action": "read_file", "args": {"path": "a"}, "ok": True, "result": ""}
    b = {"action": "write_file", "args": {"path": "a", "content": "1"}, "ok": True, "result": ""}
    assert "alternando" in detect([a, b, a, b, a, b])
    errs = [{"action": n, "args": {}, "ok": False, "result": "ERROR: ModuleNotFoundError: x"} for n in "abc"]
    assert "mismo error" in detect(errs)
    reads = [{"action": "read_file", "args": {"path": str(i)}, "ok": True, "result": ""} for i in range(8)]
    assert "solo leyendo" in detect(reads)
    assert detect([a, b]) is None


def test_stuck_loop_triggers_replan(tmp_path):
    same = {"thought": "leo", "action": "list_dir", "args": {"path": "."}}
    script = [PLAN, same, same, same, PLAN,
              {"thought": "fin", "action": "finish", "args": {"answer": "nada que hacer"}},
              {"complete": True, "missing": ""}, {"summary": "s", "lessons": [], "skill": None}]
    ctx = make_ctx(tmp_path, script, agent={"replan_after_failures": 2, "max_steps": 10})
    kinds = []
    Agent(ctx, on_event=lambda k, d: kinds.append(k)).run("¿qué ficheros hay?")
    assert "stuck" in kinds and kinds.count("plan") == 2
    ctx.close()


def test_repo_map_ranks_used_files(tmp_path):
    (tmp_path / "util.py").write_text("def ayuda(x, y):\n    return x + y\n")
    (tmp_path / "main.py").write_text("from util import ayuda\n\ndef main():\n    print(ayuda(1, 2))\n")
    (tmp_path / "web.js").write_text("function saluda() { return 1 }\n")
    m = CodeGraph(tmp_path).build().repo_map(2000)
    assert "ayuda(x, y)" in m and "main()" in m and "saluda" in m
    assert m.index("util.py") < m.index("web.js")


def test_inference_is_local_only():
    check_local("http://127.0.0.1:8080", {})
    check_local("http://localhost:8080", {})
    with pytest.raises(RuntimeError, match="solo usa modelos locales"):
        check_local("https://api.example.com/v1", {})
    check_local("http://192.168.1.5:8080", {"allow_remote": True})


def test_offline_mode_disables_network_tools(tmp_path):
    ctx = make_ctx(tmp_path, [], offline=True)
    r = ctx.registry.call("web_search", ctx, {"query": "x"})
    assert not r.ok and "sin conexión" in r.error
    from codeforge.toolselect import select_tools

    names = {s.name for s in select_tools(ctx.registry, "busca en internet", offline=True)}
    assert "web_search" not in names and "write_file" in names
    ctx.close()


@pytest.mark.skipif(not shutil.which("git"), reason="sin git")
def test_auto_commit_in_git_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    script = [PLAN, {"thought": "w", "action": "write_file", "args": {"path": "hola.py", "content": "print('hola')\n"}},
              {"thought": "r", "action": "run_shell", "args": {"command": "python3 hola.py"}},
              {"thought": "fin", "action": "finish", "args": {"answer": "ok"}},
              {"complete": True, "missing": ""}, {"summary": "s", "lessons": [], "skill": None}]
    ctx = make_ctx(tmp_path, script)
    st = Agent(ctx).run("crea hola.py que imprima hola")
    assert st["status"] == "done"
    log = subprocess.run(["git", "log", "--oneline", "--name-only"], cwd=ws, capture_output=True, text=True).stdout
    assert "codeforge: crea hola.py" in log and "hola.py" in log and ".codeforge" not in log
    ctx.close()


def test_minitest_runs_pytest_style_without_pytest(tmp_path):
    """La app de Android no tiene pytest: los tests al estilo pytest se ejecutan igual."""
    import sys

    (tmp_path / "m.py").write_text("def f(x):\n    if x < 0:\n        raise ValueError('neg')\n    return 2 * x\n")
    (tmp_path / "test_m.py").write_text(
        "import pytest\nfrom m import f\n\n@pytest.mark.parametrize('x,y', [(1, 2), (3, 6)])\ndef test_p(x, y):\n"
        "    assert f(x) == y\n\ndef test_r(tmp_path):\n    with pytest.raises(ValueError, match='neg'):\n"
        "        f(-1)\n\nclass TestC:\n    def test_x(self):\n        assert f(0) == 0\n")
    from pathlib import Path

    runner = Path(__file__).resolve().parents[1] / "codeforge" / "minitest.py"
    r = subprocess.run([sys.executable, "-I", str(runner), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "4 passed, 0 failed" in r.stdout
    (tmp_path / "test_m.py").write_text("def test_bad():\n    assert 1 == 2\n")
    r = subprocess.run([sys.executable, "-I", str(runner), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1 and "FALLO" in r.stdout
