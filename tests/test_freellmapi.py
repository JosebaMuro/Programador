"""FreeLLMAPI como modelo predeterminado (1.9.0): router simulado con http.server, respaldo a llama.cpp
local, modo sin conexión y configuración desde la CLI/WebUI. No necesita red ni modelo."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from codeforge import llm as L
from codeforge.config import Config
from codeforge.llm import (ContextOverflowError, FallbackLLM, FreeLLMAPI, MockLLM, build_llm, freellmapi_settings)

KEY = "freellmapi-test123"


class FakeRouter:
    """Imita /v1/models y /v1/chat/completions de FreeLLMAPI."""

    def __init__(self, reply="hola", status=200):
        self.reply, self.status, self.requests = reply, status, []
        router = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, headers=None):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _authed(self):
                if self.headers.get("Authorization") != f"Bearer {KEY}":
                    self._send(401, {"error": {"message": "invalid api key"}})
                    return False
                return True

            def do_GET(self):
                if not self._authed():
                    return
                self._send(200, {"data": [{"id": "auto"}, {"id": "groq/llama", "execution_status": "ready"},
                                          {"id": "gemini/flash", "execution_status": "ready"},
                                          {"id": "x/y", "execution_status": "needsKey"}]})

            def do_POST(self):
                if not self._authed():
                    return
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                router.requests.append(body)
                if router.status != 200:
                    return self._send(router.status, {"error": {"message": router.reply}})
                self._send(200, {"choices": [{"message": {"role": "assistant", "content": router.reply}}]},
                           {"X-Routed-Via": "groq/llama-3.3-70b"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def router():
    r = FakeRouter()
    yield r
    r.close()


def cfg_for(url, key=KEY, **fl):
    return {"backend": "freellmapi", "freellmapi": dict({"url": url, "api_key": key, "model": "auto"}, **fl),
            "temperature": 0.2, "max_tokens": 256}


def test_default_backend_is_freellmapi(tmp_path):
    cfg = Config.load(tmp_path / "no.yaml")
    assert cfg.get_path("llm.backend") == "freellmapi"
    assert cfg.get_path("llm.freellmapi.fallback") is True


def test_probe_and_chat(router):
    fl = FreeLLMAPI(cfg_for(router.url))
    st = fl.probe()
    assert st["up"] and st["auth"] and st["ready"] == 2 and st["url"] == router.url + "/v1"
    assert fl.chat([{"role": "user", "content": "hola"}]) == "hola"
    assert fl.last_route == "groq/llama-3.3-70b"
    req = router.requests[-1]
    assert req["model"] == "auto" and req["max_tokens"] == 256 and "response_format" not in req


def test_json_mode_sends_schema_hint(router):
    router.reply = '{"ok": true}'
    fl = FreeLLMAPI(cfg_for(router.url))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    assert fl.chat_json([{"role": "user", "content": "x"}], schema=schema) == {"ok": True}
    req = router.requests[-1]
    assert req["response_format"] == {"type": "json_object"}
    assert req["messages"][0]["role"] == "system" and '"ok"' in req["messages"][0]["content"]


def test_wrong_key_is_reported(router):
    st = FreeLLMAPI(cfg_for(router.url, key="freellmapi-mala")).probe()
    assert st["up"] and not st["auth"] and "clave" in st["error"]


def test_key_from_environment(monkeypatch):
    monkeypatch.setenv("FREELLMAPI_API_KEY", "freellmapi-env")
    assert freellmapi_settings({"freellmapi": {"api_key": ""}})["api_key"] == "freellmapi-env"


def test_remote_router_needs_allow_remote():
    with pytest.raises(RuntimeError, match="allow_remote"):
        FreeLLMAPI(cfg_for("http://192.168.1.50:3001"))
    FreeLLMAPI(dict(cfg_for("http://192.168.1.50:3001"), allow_remote=True))  # router de tu red: permitido


def test_context_overflow_is_not_hidden_by_fallback(router):
    router.status, router.reply = 400, "This model's maximum context length is 8192 tokens, exceeded"
    fb = FallbackLLM(FreeLLMAPI(cfg_for(router.url)), lambda: MockLLM(["local"]))
    with pytest.raises(ContextOverflowError):
        fb.chat([{"role": "user", "content": "x"}])
    assert fb.active == "freellmapi"


def test_falls_back_to_local_when_router_fails(router):
    router.status, router.reply = 503, "all providers exhausted"
    local = MockLLM(["respuesta local"])
    fb = FallbackLLM(FreeLLMAPI(cfg_for(router.url)), lambda: local)
    assert fb.chat([{"role": "user", "content": "x"}]) == "respuesta local"
    assert fb.active == "local" and "503" in fb.last_error
    # mientras dura la pausa no se vuelve a molestar al router
    n = len(router.requests)
    local.script.append("otra")
    assert fb.chat([{"role": "user", "content": "y"}]) == "otra"
    assert len(router.requests) == n
    # pasada la pausa se reintenta y, si responde, vuelve a FreeLLMAPI
    router.status, router.reply, fb._retry_at = 200, "de vuelta", 0
    assert fb.chat([{"role": "user", "content": "z"}]) == "de vuelta" and fb.active == "freellmapi"


def test_build_llm_uses_local_when_router_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "local_llm", lambda llm_cfg, home=None: MockLLM(["local"]))
    cfg = Config.load(tmp_path / "no.yaml", {"llm": cfg_for("http://127.0.0.1:9")})
    llm = build_llm(cfg, tmp_path)
    assert isinstance(llm, FallbackLLM) and llm.active == "local" and "no responde" in llm.last_error
    assert llm.chat([{"role": "user", "content": "x"}]) == "local"


def test_build_llm_without_fallback_fails_clearly(tmp_path):
    cfg = Config.load(tmp_path / "no.yaml", {"llm": cfg_for("http://127.0.0.1:9", fallback=False)})
    with pytest.raises(RuntimeError, match="FreeLLMAPI no responde"):
        build_llm(cfg, tmp_path)


def test_offline_never_uses_freellmapi(monkeypatch, router, tmp_path):
    started = []

    class FakeServer(MockLLM):
        def __init__(self, cfg, home=None):
            super().__init__()

        def ensure_running(self):
            started.append(True)

    monkeypatch.setattr(L, "ServerLLM", FakeServer)
    cfg = Config.load(tmp_path / "no.yaml", {"llm": cfg_for(router.url), "offline": True})
    llm = build_llm(cfg, tmp_path)
    assert isinstance(llm, FakeServer) and started and not router.requests


def test_build_llm_prefers_router(router, tmp_path):
    cfg = Config.load(tmp_path / "no.yaml", {"llm": cfg_for(router.url)})
    llm = build_llm(cfg, tmp_path)
    assert isinstance(llm, FallbackLLM) and llm.active == "freellmapi"
    assert llm.chat([{"role": "user", "content": "x"}]) == "hola"
    assert llm.embed("texto") and len(llm.embed("texto")) == 384  # embeddings locales: no salen del equipo


def test_cli_saves_key_and_nested_yaml(tmp_path):
    from codeforge.__main__ import main

    p = tmp_path / "config.yaml"
    p.write_text("llm:\n  backend: server   # comentario\n  temperature: 0.2\n", encoding="utf-8")
    main(["--config", str(p), "freellmapi", "clave", "freellmapi-abc"])
    main(["--config", str(p), "freellmapi", "modelo", "auto:smart"])
    main(["--config", str(p), "freellmapi", "usar"])
    cfg = Config.load(p)
    assert cfg.get_path("llm.freellmapi.api_key") == "freellmapi-abc"
    assert cfg.get_path("llm.freellmapi.model") == "auto:smart"
    assert cfg.get_path("llm.backend") == "freellmapi" and cfg.get_path("llm.temperature") == 0.2
    assert "# comentario" in p.read_text(encoding="utf-8")


def test_webui_status_and_form(router, tmp_path):
    import urllib.request

    from codeforge.webui.server import Runner, serve

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"llm:\n  backend: freellmapi\n  server_url: http://127.0.0.1:9\n  freellmapi:\n"
                   f"    url: {router.url}\n    api_key: \"\"\n", encoding="utf-8")
    runner = Runner(cfg)
    httpd, _ = serve(str(cfg), "127.0.0.1", 0, runner=runner, block=False)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def status():
        with urllib.request.urlopen(base + "/api/status", timeout=10) as r:
            return json.loads(r.read())["freellmapi"]

    try:
        st = status()
        assert st["up"] and not st["auth"]  # sin clave
        req = urllib.request.Request(base + "/api/config", json.dumps({"set": {"llm.freellmapi.api_key": KEY}}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
        st = status()
        assert st["up"] and st["auth"] and st["ready"] == 2
    finally:
        httpd.shutdown()
