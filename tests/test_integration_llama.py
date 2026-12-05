"""Integración con llama-server REAL (opcional).

    CODEFORGE_LLAMA_BIN=/ruta/llama-server  CODEFORGE_TEST_MODEL=/ruta/modelo.gguf  pytest tests/test_integration_llama.py

Comprueba arranque, salida JSON forzada por esquema (incluido el esquema por herramienta del agente)
y una tarea completa del agente. Con un modelo real pequeño la tarea suele completarse; con uno de
pesos aleatorios se comprueba que el agente no se cae.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from codeforge.agent import PLAN_SCHEMA, Agent, Context, act_schema
from codeforge.config import Config
from codeforge.llm import ServerLLM
from codeforge.tools.base import ToolRegistry

BIN, MODEL = os.environ.get("CODEFORGE_LLAMA_BIN"), os.environ.get("CODEFORGE_TEST_MODEL")
pytestmark = pytest.mark.skipif(not (BIN and MODEL), reason="define CODEFORGE_LLAMA_BIN y CODEFORGE_TEST_MODEL")


@pytest.fixture(scope="module")
def server():
    srv = ServerLLM({"server_url": "http://127.0.0.1:18181", "model_path": MODEL, "server_bin": BIN, "n_ctx": 4096,
                     "n_gpu_layers": 0, "max_tokens": 512, "temperature": 0.2}, Path(tempfile.mkdtemp()))
    srv.ensure_running(wait=300)
    yield srv
    srv.close()


def _first_ok(fn, tries: int = 3):
    """Un modelo de pesos aleatorios puede no cerrar una cadena antes de max_tokens; con uno real no pasa."""
    err = None
    for _ in range(tries):
        try:
            return fn()
        except RuntimeError as e:
            err = e
    raise err


def test_schema_constrained_json(server):
    plan = _first_ok(lambda: server.chat_json([{"role": "user", "content": "Planifica: crear hola.py"}],
                                              schema=PLAN_SCHEMA))
    assert set(plan) >= {"analysis", "steps", "success_criteria"} and plan["steps"]
    reg = ToolRegistry(Path(tempfile.mkdtemp())).load_all()
    d = _first_ok(lambda: server.chat_json([{"role": "user", "content": "Elige una herramienta"}],
                                           schema=act_schema(list(reg.tools.values()))))
    assert d["action"] in set(reg.tools) | {"finish"}
    spec = reg.tools.get(d["action"])
    if spec:  # la gramática obliga a incluir los argumentos obligatorios
        assert set(spec.required) <= set(d["args"])


def test_agent_survives_real_model(server, tmp_path):
    cfg = Config.load(tmp_path / "x.yaml", {
        "llm": {"backend": "server", "server_url": server.url, "max_tokens": 512},
        "agent": {"max_steps": 4}, "safety": {"mode": "safe"},
        "sandbox": {"mode": "local", "python_env": False},
        "workspace": {"root": str(tmp_path / "ws")}, "memory": {"db": str(tmp_path / "m.db")},
        "tools": {"user_dir": str(tmp_path / "t")}})
    ctx = Context(cfg, server)
    st = Agent(ctx).run("crea hola.py que imprima hola")
    assert st["status"] in ("done", "max_steps", "failed") and st["step"] >= 1
    ctx.memory.close()
