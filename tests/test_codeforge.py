"""Pruebas de extremo a extremo con un LLM simulado (no requieren modelo GGUF)."""
from __future__ import annotations

import json
from pathlib import Path
import textwrap

import pytest

from codeforge.agent import Agent, Context
from codeforge.codegraph import CodeGraph
from codeforge.config import Config
from codeforge.graph import END, StateGraph
from codeforge.llm import MockLLM, extract_json
from codeforge.safety import PermissionDenied

PLUGIN = textwrap.dedent('''
    from codeforge.tools.base import tool

    @tool("word_count", "Cuenta las palabras de un fichero del workspace",
          params={"path": {"type": "string"}}, required=["path"])
    def word_count(ctx, path):
        return len(ctx.policy.check_path(path, write=False).read_text().split())
''')
PLUGIN_TESTS = textwrap.dedent('''
    (ctx.workspace / "a.txt").write_text("uno dos tres")
    assert tools["word_count"](path="a.txt") == 3
''')


def make_ctx(tmp_path, script, mode="auto"):
    cfg = Config.load(tmp_path / "no-config.yaml", {
        "llm": {"backend": "mock"}, "safety": {"mode": mode},
        "sandbox": {"mode": "local", "timeout": 60},
        "workspace": {"root": str(tmp_path / "ws")},
        "memory": {"db": str(tmp_path / "mem.db")},
        "tools": {"user_dir": str(tmp_path / "plugins")},
    })
    return Context(cfg, MockLLM(script), ask=None)


def test_graph_engine_conditional_and_checkpoint(tmp_path):
    g = StateGraph()
    g.add_node("inc", lambda s: {"n": s["n"] + 1})
    g.add_conditional_edges("inc", lambda s: END if s["n"] >= 3 else "inc")
    ck = tmp_path / "ck.json"
    st = g.run({"n": 0}, checkpoint=ck)
    assert st["n"] == 3 and json.loads(ck.read_text())["n"] == 3


def test_extract_json_tolerant():
    assert extract_json('bla ```json\n{"a": 1}\n``` fin') == {"a": 1}
    assert extract_json('texto {"b": {"c": 2}} más') == {"b": {"c": 2}}


def test_full_autonomous_task_with_self_created_tool(tmp_path):
    script = [
        {"analysis": "simple", "steps": ["crear script", "ejecutarlo", "crear herramienta", "usarla"],
         "success_criteria": ["hello.py imprime hola"]},
        {"thought": "escribo", "action": "write_file", "args": {"path": "hello.py", "content": "print('hola mundo')\n"}},
        {"thought": "pruebo", "action": "run_python", "args": {"code": "exec(open('hello.py').read())"}},
        {"thought": "necesito contar palabras a menudo", "action": "create_tool",
         "args": {"name": "word_count", "code": PLUGIN, "tests": PLUGIN_TESTS, "reason": "contar palabras"}},
        {"thought": "uso mi herramienta", "action": "word_count", "args": {"path": "hello.py"}},
        {"thought": "listo", "action": "finish", "args": {"answer": "Creado hello.py"}},
        {"complete": True, "missing": ""},
        {"summary": "ok", "lessons": ["Probar siempre el script tras crearlo"],
         "skill": {"name": "script_python", "description": "crear y probar script", "steps": ["write", "run"]}},
    ]
    ctx = make_ctx(tmp_path, script)
    events = []
    st = Agent(ctx, on_event=lambda k, d: events.append(k)).run("crea hello.py")
    assert st["status"] == "done", st
    hist = {h["action"]: h for h in st["history"]}
    assert "hola mundo" in hist["run_python"]["result"]
    assert hist["create_tool"]["ok"], hist["create_tool"]["result"]
    assert hist["word_count"]["ok"] and hist["word_count"]["result"].strip() == "2"
    assert "word_count" in ctx.registry.tools
    # aprendizaje persistente
    assert ctx.memory.search_lessons("probar script")
    assert ctx.memory.search_skills("crear y probar script python")
    assert ctx.memory.tool_stats()["write_file"]["ok"] == 1
    assert {"plan", "act", "observe", "verify", "reflect"} <= set(events)
    ctx.close()


def test_toolsmith_rejects_broken_and_rolls_back(tmp_path):
    ctx = make_ctx(tmp_path, [])
    reg = ctx.registry
    bad = reg.call("create_tool", ctx, {"name": "wc", "code": PLUGIN, "tests": "assert tools['word_count'](path='x') == 99"})
    assert not bad.ok and "Validación fallida" in bad.error
    assert reg.call("create_tool", ctx, {"name": "wc", "code": PLUGIN, "tests": PLUGIN_TESTS}).ok
    v2 = PLUGIN.replace("split())", "split()) * 10")
    assert reg.call("update_tool", ctx, {"name": "wc", "code": v2, "reason": "romper", "tests": ""}).ok
    (ctx.workspace / "t.txt").write_text("a b")
    assert reg.call("word_count", ctx, {"path": "t.txt"}).output == 20
    assert reg.call("rollback_tool", ctx, {"name": "wc"}).ok
    assert reg.call("word_count", ctx, {"path": "t.txt"}).output == 2
    syntax = reg.call("create_tool", ctx, {"name": "rota", "code": "def (:", "tests": ""})
    assert not syntax.ok and "SyntaxError" in syntax.error
    ctx.close()


def test_builtin_override_and_restore(tmp_path):
    ctx = make_ctx(tmp_path, [])
    code = PLUGIN.replace('"word_count"', '"system_info"')
    assert not ctx.registry.call("create_tool", ctx, {"name": "si", "code": code, "tests": ""}).ok
    assert ctx.registry.call("create_tool", ctx, {"name": "si", "code": code, "tests": "", "override": True}).ok
    assert ctx.registry.tools["system_info"].source != "builtin"
    assert ctx.registry.call("delete_tool", ctx, {"name": "si"}).ok
    assert ctx.registry.tools["system_info"].source == "builtin"
    ctx.close()


def test_safety_policy(tmp_path):
    ctx = make_ctx(tmp_path, [], mode="safe")
    r = ctx.registry.call("run_shell", ctx, {"command": "echo hi", "target": "host"})
    assert not r.ok and "Modo seguro" in r.error
    r = ctx.registry.call("read_file", ctx, {"path": "/etc/hostname"})
    assert not r.ok
    with pytest.raises(PermissionDenied):
        ctx.policy.check_command("rm -rf /", "sandbox")
    assert ctx.registry.call("run_shell", ctx, {"command": "echo sandbox-ok"}).ok
    ctx.close()


def test_edit_backup_undo_and_codegraph(tmp_path):
    ctx = make_ctx(tmp_path, [])
    reg = ctx.registry
    src = "def a():\n    return b()\n\ndef b():\n    return 1\n\nclass C(object):\n    def m(self):\n        return a()\n"
    reg.call("write_file", ctx, {"path": "pkg/mod.py", "content": src})
    assert reg.call("edit_file", ctx, {"path": "pkg/mod.py", "old": "return 1", "new": "return 2"}).ok
    assert "return 2" in (ctx.workspace / "pkg/mod.py").read_text()
    assert reg.call("undo_file", ctx, {"path": "pkg/mod.py"}).ok
    assert "return 1" in (ctx.workspace / "pkg/mod.py").read_text()
    g = CodeGraph(ctx.workspace).build()
    assert "pkg/mod.py::a" in g.callers("b")
    assert "pkg/mod.py::C.m" in g.impact("b")
    assert "mod.py" in reg.call("code_graph", ctx, {"query": "summary"}).output
    ctx.close()


def test_replan_after_repeated_failures(tmp_path):
    fail = {"thought": "leo", "action": "read_file", "args": {"path": "no_existe.py"}}
    script = [
        {"analysis": "a", "steps": ["x"], "success_criteria": ["y"]},
        fail, dict(fail, args={"path": "no2.py"}), dict(fail, args={"path": "no3.py"}),
        {"analysis": "nuevo", "steps": ["crear"], "success_criteria": ["y"]},
        {"thought": "fin", "action": "finish", "args": {"answer": "ok"}},
        {"complete": True, "missing": ""},
        {"summary": "s", "lessons": ["comprobar que existe el fichero con list_dir"], "skill": None},
    ]
    ctx = make_ctx(tmp_path, script)
    st = Agent(ctx).run("tarea")
    assert st["replans"] == 1 and st["status"] == "done"
    ctx.close()


def test_webui_end_to_end(tmp_path):
    """Lanza una tarea desde la API web, responde una confirmación y revisa config/herramientas/memoria."""
    import time
    import urllib.request

    from codeforge.webui.server import Runner, serve

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(textwrap.dedent(f"""
        llm: {{backend: mock}}
        safety: {{mode: ask}}
        sandbox: {{mode: local}}
        workspace: {{root: {tmp_path / 'ws'}}}
        memory: {{db: {tmp_path / 'mem.db'}}}
        tools: {{user_dir: {tmp_path / 'plugins'}}}
    """))
    runner = Runner(cfg_file)
    runner.mock_llm = MockLLM([
        {"analysis": "a", "steps": ["s"], "success_criteria": ["c"]},
        {"thought": "host", "action": "run_shell", "args": {"command": "echo desde-host", "target": "host"}},
        {"thought": "fin", "action": "finish", "args": {"answer": "hecho"}},
        {"complete": True, "missing": ""},
        {"summary": "ok", "lessons": ["Comprobar la salida del comando antes de terminar la tarea"], "skill": None},
    ])
    httpd, _ = serve(str(cfg_file), "127.0.0.1", 0, token="t0k", runner=runner, block=False)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None, token="t0k"):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "X-Token": token})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    try:
        with pytest.raises(urllib.error.HTTPError):
            call("/api/status", token="malo")
        assert "CodeForge" in urllib.request.urlopen(base + "/").read().decode()
        call("/api/run", {"goal": "probar", "images": []})
        qid = None
        for _ in range(100):  # espera la confirmación de seguridad
            qs = [e for e in runner.events if e["kind"] == "confirm"]
            if qs:
                qid = qs[0]["data"]["id"]
                break
            time.sleep(0.05)
        assert qid and call("/api/answer", {"id": qid, "value": True})["ok"]
        for _ in range(200):
            if any(e["kind"] == "task_end" for e in runner.events):
                break
            time.sleep(0.05)
        end = [e for e in runner.events if e["kind"] == "task_end"][0]["data"]
        assert end["status"] == "done", end
        obs = [e["data"] for e in runner.events if e["kind"] == "observe"][0]
        assert obs["ok"] and "desde-host" in obs["result"]
        # configuración por formulario
        assert call("/api/config", {"set": {"agent.max_steps": 12}})["reloaded"]
        assert call("/api/config")["effective"]["agent"]["max_steps"] == 12
        assert any(t["name"] == "write_file" for t in call("/api/tools")["tools"])
        assert call("/api/memory")["lessons"]
        call("/api/file", {"path": "x/hola.txt", "content": "hola"})
        assert call("/api/file?path=x/hola.txt")["content"] == "hola"
        with pytest.raises(urllib.error.HTTPError):
            call("/api/file?path=../../etc/passwd")
    finally:
        httpd.shutdown()


# ----------------------------------------------------------------------------- PyBox
def _pybox_or_skip(tmp_path, **cfg):
    import sys

    from codeforge.sandbox import Sandbox

    if not sys.platform.startswith("linux"):
        pytest.skip("pruebas de aislamiento de PyBox solo en Linux")
    sb = Sandbox({"mode": "auto", "python_env": False, **cfg}, tmp_path / "ws", tmp_path / "state")
    if sb.backend != "pybox-linux":
        pytest.skip(f"namespaces no disponibles: {sb.probe_error}")
    return sb


def test_pybox_isolation(tmp_path):
    secret = tmp_path / "fuera" / "secreto.txt"
    secret.parent.mkdir()
    secret.write_text("no deberías verme")
    sb = _pybox_or_skip(tmp_path)

    r = sb.run("echo hola > dentro.txt && cat dentro.txt && hostname")
    assert r["returncode"] == 0 and "hola" in r["stdout"] and "pybox" in r["stdout"]
    assert (sb.workspace / "dentro.txt").exists()                      # el workspace es real y escribible
    assert sb.run(f"cat {secret}")["returncode"] != 0                 # el resto del disco no existe
    assert sb.run("touch /usr/x")["returncode"] != 0                  # sistema en solo lectura
    assert sb.run("touch /etc/x")["returncode"] != 0
    assert int(sb.run("ls /proc | grep -c '^[0-9]'")["stdout"]) < 10    # pid namespace propio
    net = sb.run("python3 -c \"import socket; socket.create_connection(('1.1.1.1', 80), 2)\"")
    assert net["returncode"] != 0 and "unreachable" in net["stderr"].lower()
    assert "Operation not permitted" in sb.run("unshare -r true")["stderr"]   # seccomp
    t = sb.run("sleep 60 & sleep 60", timeout=2)
    assert t["returncode"] == -9 and t["duration"] < 10
    (sb.workspace / ".codeforge" / "backups").mkdir(parents=True, exist_ok=True)
    assert "backups" not in sb.run("ls -a /workspace/.codeforge")["stdout"]   # datos internos ocultos


def test_pybox_memory_limit(tmp_path):
    sb = _pybox_or_skip(tmp_path, memory_mb=256, cgroups="off")
    r = sb.run("python3 -c \"x = bytearray(1024**3)\"")
    assert r["returncode"] != 0 and "MemoryError" in r["stderr"]


def test_toolsmith_validates_inside_pybox(tmp_path):
    from pathlib import Path

    _pybox_or_skip(tmp_path)
    ctx = make_ctx(tmp_path, [])
    ctx.sandbox = __import__("codeforge.sandbox", fromlist=["Sandbox"]).Sandbox(
        {"mode": "auto", "python_env": False}, ctx.workspace, tmp_path / "st")
    host_file = tmp_path / "host_only.txt"
    host_file.write_text("x")
    tests = PLUGIN_TESTS + textwrap.dedent(f'''
        import os
        assert os.environ.get("CODEFORGE_SANDBOX") == "pybox-linux"
        assert not os.path.exists({str(host_file)!r}), "la validación no debe ver el anfitrión"
    ''')
    r = ctx.registry.call("create_tool", ctx, {"name": "wc_box", "code": PLUGIN, "tests": tests})
    assert r.ok, r.error
    assert Path(host_file).exists()
    ctx.close()


def test_agent_task_in_pybox_with_own_python_env(tmp_path):
    script = [
        {"analysis": "a", "steps": ["s"], "success_criteria": ["c"]},
        {"thought": "m", "action": "write_file", "args": {"path": "calc.py", "content": "def suma(a, b):\n    return a + b\n"}},
        {"thought": "t", "action": "write_file", "args": {"path": "test_calc.py", "content":
            "import unittest\nfrom calc import suma\n\nclass T(unittest.TestCase):\n    def test_s(self):\n        self.assertEqual(suma(2, 3), 5)\n"}},
        {"thought": "r", "action": "run_tests", "args": {}},
        {"thought": "p", "action": "run_python", "args": {"code": "import sys, os; print(sys.prefix); print(os.environ['CODEFORGE_SANDBOX'])"}},
        {"thought": "f", "action": "finish", "args": {"answer": "ok"}},
        {"complete": True, "missing": ""},
        {"summary": "s", "lessons": [], "skill": None},
    ]
    _pybox_or_skip(tmp_path)
    cfg = Config.load(tmp_path / "none.yaml", {
        "llm": {"backend": "mock"}, "safety": {"mode": "auto"},
        "sandbox": {"mode": "pybox", "python_packages": [], "state_dir": str(tmp_path / "st")},
        "workspace": {"root": str(tmp_path / "ws2")}, "memory": {"db": str(tmp_path / "m.db")},
        "tools": {"user_dir": str(tmp_path / "pl")}})
    ctx = Context(cfg, MockLLM(script))
    st = Agent(ctx).run("calc")
    h = {x["action"]: x for x in st["history"]}
    assert st["status"] == "done", st["history"]
    assert h["run_tests"]["ok"] and "OK" in h["run_tests"]["result"]           # unittest dentro del contenedor
    assert ".venv" in h["run_python"]["result"] and "pybox-linux" in h["run_python"]["result"]
    ctx.close()


# ----------------------------------------------------------------------------- temas de la WebUI
def test_webui_themes(tmp_path):
    import yaml

    from codeforge.webui.server import _clean_theme, load_themes, set_yaml_values

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("llm:\n  temperature: 0.2   # comentario\nwebui:\n  theme: grafito\n")
    themes_dir = tmp_path / "data" / "themes"
    themes_dir.mkdir(parents=True)
    good = json.loads((Path(__file__).resolve().parents[1] / "codeforge/webui/themes/forja.json").read_text())
    good.update(name="mio", label="Mío")
    (themes_dir / "mio.json").write_text(json.dumps(good))
    (themes_dir / "malo.json").write_text(json.dumps({"name": "malo", "light": {"bg": "red;} body{display:none"}}))
    r = load_themes(Config.load(cfg_file))
    names = [t["name"] for t in r["themes"]]
    assert names[:7] == ["forja", "grafito", "fiordo", "papel", "terminal", "holograma", "contraste"] and "mio" in names
    assert "malo.json" in r["errors"] and "malo" not in names          # sin inyección de CSS
    assert r["default"] == "grafito"
    for t in r["themes"]:                                               # todos los colores, validados
        for mode in ("light", "dark"):
            if mode in t:
                assert all(";" not in v and "}" not in v for v in t[mode].values())
    with pytest.raises(ValueError):
        _clean_theme({"name": "x/../y", "light": good["light"]}, "user")
    # el editor de YAML conserva comentarios
    out = set_yaml_values(cfg_file.read_text(), {"webui.theme": "papel", "webui.theme_mode": "dark",
                                                "llm.temperature": 0.4, "nuevo.clave": True})
    assert "# comentario" in out
    d = yaml.safe_load(out)
    assert d["webui"] == {"theme": "papel", "theme_mode": "dark"} and d["llm"]["temperature"] == 0.4
    assert d["nuevo"]["clave"] is True


def test_theme_effects_whitelist():
    from codeforge.webui.server import _clean_theme

    base = json.loads((Path(__file__).resolve().parents[1] / "codeforge/webui/themes/holograma.json").read_text())
    t = _clean_theme(dict(base, effects=["glow", "grid", "evil{}", "scanlines"]), "user")
    assert t["effects"] == ["glow", "grid", "scanlines"] and "light" not in t and "dark" in t


def test_prompt_fits_small_context_and_recovers_from_overflow(tmp_path):
    """Con poco contexto el prompt se compacta; si el servidor aun así lo rechaza, se reintenta más corto."""
    from codeforge.llm import ContextOverflowError

    calls = {"n": 0, "sizes": []}

    def model(messages):
        calls["n"] += 1
        size = sum(len(m["content"]) if isinstance(m["content"], str) else 0 for m in messages)
        calls["sizes"].append(size)
        if calls["n"] == 1:
            return {"analysis": "a", "steps": ["s"], "success_criteria": ["c"]}
        if calls["n"] == 2:
            raise ContextOverflowError("request (5000 tokens) exceeds the available context size (4096 tokens)")
        if calls["n"] == 3:
            return {"thought": "t", "action": "finish", "args": {"answer": "ok"}}
        if calls["n"] == 4:
            return {"complete": True, "missing": ""}
        return {"summary": "s", "lessons": [], "skill": None}

    ctx = make_ctx(tmp_path, model)
    ctx.cfg["llm"]["n_ctx"] = 4096
    ctx.cfg["llm"]["max_tokens"] = 1024
    ctx.memory.add_lesson("x" * 300)
    agent = Agent(ctx)
    st = agent.run("tarea con historial largo")
    assert st["status"] == "done", st
    budget = agent._ctx_chars()
    assert calls["sizes"][1] <= budget                 # primer intento ya dentro del presupuesto
    assert calls["sizes"][2] < calls["sizes"][1]       # tras el desbordamiento, prompt más corto
    long_hist = {"history": [{"step": i, "thought": "p" * 500, "action": "read_file", "args": {"path": "a"},
                              "ok": True, "result": "r" * 6000} for i in range(40)]}
    txt = agent._history_text(long_hist, 8, max_chars=3000, obs_limit=500)
    assert len(txt) <= 3600 and "omitidos" in txt
    ctx.close()


def test_hardware_min_context():
    from codeforge.hardware import GPU, Hardware, recommend

    low = Hardware("linux", "x86_64", False, "c", 2, 2, [], 2048, [], False)
    assert recommend(low)["n_ctx"] >= 8192
    big = Hardware("linux", "x86_64", False, "c", 8, 16, ["avx2"], 65536, [GPU("nvidia", "RTX", 24576, "560.94", "12.6")], True)
    r = recommend(big)
    assert r["backend"] == "cuda" and r["n_ctx"] == 32768 and r["n_gpu_layers"] == -1


def test_bundled_llama_server_is_used_offline(tmp_path, monkeypatch):
    """Con binarios incluidos que cubren la variante elegida, no se toca la red."""
    import os
    import sys

    from codeforge import provision
    from codeforge.hardware import Hardware

    if os.name == "nt" or not sys.platform.startswith("linux"):
        pytest.skip("prueba de binarios POSIX")
    pre = tmp_path / "prebuilt" / "linux-x64"
    pre.mkdir(parents=True)
    exe = pre / "llama-server"
    exe.write_text("#!/bin/sh\necho 'version: 9999 (prueba)'\n")
    exe.chmod(0o755)
    (pre / "libggml-vulkan.so").write_bytes(b"x")
    (pre / "BUILD_INFO.txt").write_text("llama.cpp abc123\n")

    def no_compiler(*a, **k):
        raise RuntimeError("sin compilador C++")

    monkeypatch.setattr(provision, "build_from_source", no_compiler)
    hw_cpu = Hardware("linux", "x86_64", False, "c", 4, 8, ["avx2"], 16000, [], False)
    r = provision.install_llama(tmp_path, hw_cpu, {"llama_variant": "cpu"})
    assert r["server_bin"] == "bin/llama-server" and r["variant"] == "cpu" and "incluido" in r["source"]
    assert (tmp_path / "bin" / "libggml-vulkan.so").exists()
    from codeforge.hardware import GPU

    hw_vk = Hardware("linux", "x86_64", False, "c", 4, 8, ["avx2"], 16000, [GPU("amd", "Radeon RX 7600", 8176)], True)
    assert provision.install_llama(tmp_path, hw_vk, {"llama_variant": "vulkan"})["variant"] == "vulkan"
    # cargador Vulkan presente pero sin GPU: funciona igual, pero se informa como CPU
    hw_vk_nogpu = Hardware("linux", "x86_64", False, "c", 4, 8, ["avx2"], 16000, [], True)
    assert provision.install_llama(tmp_path, hw_vk_nogpu, {"llama_variant": "vulkan"})["variant"] == "cpu"
    # CUDA no está incluido: sin compilador cae al incluido, que aprovecha la GPU con Vulkan
    r = provision.install_llama(tmp_path, hw_vk, {"llama_variant": "cuda"})
    assert r["variant"] == "vulkan" and "incluido" in r["source"]


def test_model_download_from_hugging_face(tmp_path, monkeypatch):
    """Descarga del modelo durante la instalación: API de Hugging Face, reanudación, SHA-256 y repo de respaldo."""
    import hashlib
    import http.server
    import json
    import threading

    from codeforge import provision

    weights, mmproj = b"GGUF" + bytes(range(256)) * 4000, b"GGUF-mmproj" * 500
    files = {"org/Modelo-GGUF": {"Modelo-Q4_K_M.gguf": weights, "Modelo-Q8_0.gguf": b"x", "mmproj-Modelo-f16.gguf": mmproj}}
    hits = []

    class HF(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            parts = self.path.split("?")[0].strip("/").split("/")
            if parts[:2] == ["api", "models"]:
                repo = "/".join(parts[2:4])
                if repo not in files:
                    return self.send_error(404)
                sib = [{"rfilename": n, "size": len(b), "lfs": {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)}}
                       for n, b in files[repo].items()]
                body = json.dumps({"siblings": sib}).encode()
            else:
                body = files["/".join(parts[:2])][parts[-1]]
            start = int(self.headers.get("Range", "bytes=0-")[6:].split("-")[0] or 0)
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body) - start))
            self.end_headers()
            self.wfile.write(body[start:])

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HF)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("HF_ENDPOINT", f"http://127.0.0.1:{srv.server_port}")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "Modelo-Q4_K_M.gguf.part").write_bytes(weights[:1000])  # descarga interrumpida
    rec = {"model_repos": ["org/NoExiste-GGUF", "org/Modelo-GGUF"], "quant": "Q4_K_M", "vision": True}
    try:
        m = provision.install_model(tmp_path, rec)
        assert m == {"model_path": "models/Modelo-Q4_K_M.gguf", "mmproj_path": "models/mmproj-Modelo-f16.gguf",
                     "source": "org/Modelo-GGUF"}
        assert (tmp_path / m["model_path"]).read_bytes() == weights
        assert (tmp_path / m["mmproj_path"]).read_bytes() == mmproj
        files["org/Modelo-GGUF"]["Modelo-Q4_K_M.gguf"] = weights[:-1] + b"!"  # manipulado: SHA-256 publicado no cambia
        (tmp_path / m["model_path"]).unlink()
        orig = provision._hf_files
        monkeypatch.setattr(provision, "_hf_files", lambda r: [dict(f, sha256=hashlib.sha256(weights).hexdigest())
                                                               if f["name"].endswith("Q4_K_M.gguf") else f for f in orig(r)])
        with pytest.raises(RuntimeError, match="SHA-256"):
            provision.install_model(tmp_path, dict(rec, model_repos=["org/Modelo-GGUF"]))
    finally:
        srv.shutdown()
