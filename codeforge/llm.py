"""Capa LLM sobre llama.cpp.

Backends:
  * ServerLLM  -> llama-server (API compatible OpenAI). Soporta visión (--mmproj),
                  salida JSON forzada por esquema (gramática GBNF generada por llama.cpp)
                  y embeddings (/embedding). Puede arrancar el binario automáticamente.
  * InprocLLM  -> llama-cpp-python en el mismo proceso.
  * FreeLLMAPI -> router FreeLLMAPI (niveles gratuitos de muchos proveedores, API OpenAI);
                  predeterminado desde 1.9.0, con llama.cpp local como respaldo automático (FallbackLLM).
  * MockLLM    -> respuestas guionizadas para pruebas.
"""
from __future__ import annotations

import atexit
import base64
import hashlib
import json
import math
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from codeforge import placement

Message = dict[str, Any]


# ----------------------------------------------------------------- utilidades
def image_to_data_uri(path: str | Path) -> str:
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()


def user_message(text: str, images: Iterable[str | Path] = ()) -> Message:
    imgs = list(images)
    if not imgs:
        return {"role": "user", "content": text}
    parts: list[dict] = [{"type": "text", "text": text}]
    for im in imgs:
        parts.append({"type": "image_url", "image_url": {"url": image_to_data_uri(im)}})
    return {"role": "user", "content": parts}


def extract_json(text: str) -> Any:
    """Extrae el primer objeto JSON válido de un texto (tolerante a ```json ...```)."""
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    depth, start = 0, None
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    return json.loads(text[start : i + 1])
                except Exception:
                    start = None
    raise ValueError("No se encontró JSON válido en la respuesta del modelo")


def hash_embedding(text: str, dim: int = 384) -> list[float]:
    """Embedding de respaldo (bag-of-ngrams con hashing) cuando no hay modelo de embeddings."""
    vec = [0.0] * dim
    tokens = re.findall(r"\w+", text.lower())
    grams = tokens + [a + "_" + b for a, b in zip(tokens, tokens[1:])]
    for g in grams:
        h = int(hashlib.md5(g.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0 if (h >> 8) & 1 else -1.0
    n = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / n for v in vec]


class ContextOverflowError(RuntimeError):
    """La petición no cabe en el contexto del modelo (n_ctx)."""


# ----------------------------------------------------------------- base
class BaseLLM:
    supports_vision = False

    def chat(self, messages: list[Message], *, schema: dict | None = None,
             temperature: float | None = None, max_tokens: int | None = None) -> str:
        raise NotImplementedError

    def chat_json(self, messages: list[Message], schema: dict | None = None, retries: int = 2) -> dict:
        last_err: Exception | None = None
        msgs = list(messages)
        for attempt in range(retries + 1):
            try:
                raw = self.chat(msgs, schema=schema)
            except ContextOverflowError:
                raise  # repetir la misma petición no sirve: quien llama debe acortarla
            except Exception as e:  # noqa: BLE001 - p.ej. respuesta truncada que el servidor no puede analizar
                last_err = e
                time.sleep(0.5 * (attempt + 1))
                continue
            try:
                data = extract_json(raw)
                if isinstance(data, dict):
                    return data
                raise ValueError("La respuesta JSON no es un objeto")
            except Exception as e:  # pide corrección al modelo
                last_err = e
                msgs = msgs + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"Respuesta inválida ({e}). Devuelve SOLO un objeto JSON válido."},
                ]
        raise RuntimeError(f"El modelo no devolvió JSON válido: {last_err}")

    def embed(self, text: str) -> list[float]:
        return hash_embedding(text)


# ----------------------------------------------------------------- llama-server
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"}


def check_local(url: str, cfg: dict, what: str = "llm.server_url") -> None:
    """Garantía de inferencia 100 % local: el modelo tiene que estar en esta máquina, salvo que se
    permita a propósito un servidor de la red de casa con ``llm.allow_remote: true``."""
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    if host in LOCAL_HOSTS or cfg.get("allow_remote"):
        return
    raise RuntimeError(f"{what} apunta a otra máquina ({host}). CodeForge solo usa modelos locales o servidores "
                       "de esta máquina; si es un servidor tuyo de tu red "
                       "(llama-server o FreeLLMAPI), pon llm.allow_remote: true en config.yaml")


def requests_session():
    import requests

    s = requests.Session()
    s.trust_env = False
    return s


class ServerLLM(BaseLLM):
    def __init__(self, cfg: dict, home: Path | None = None):
        import requests  # noqa: F401  (comprobación temprana)

        self.cfg = cfg
        self.url = cfg["server_url"].rstrip("/")
        check_local(self.url, cfg)
        # sesión que ignora HTTP(S)_PROXY del sistema: llama-server está en esta máquina y un proxy
        # corporativo no debe ver (ni romper) las peticiones al modelo
        self._http = requests_session()
        self.timeout = cfg.get("timeout", 600)
        self.home = home or Path.cwd()
        self.proc: subprocess.Popen | None = None
        self.supports_vision = bool(cfg.get("mmproj_path"))
        self._embed_ok: bool | None = None
        # modelo de embeddings propio: segundo llama-server --embeddings en el puerto siguiente
        self.embed_proc: subprocess.Popen | None = None
        self.embed_url = ""
        self._embed_target: str | None = None
        if cfg.get("embed_model_path"):
            base, port = self.url.rsplit(":", 1)
            self.embed_url = (cfg.get("embed_server_url") or f"{base}:{int(port.split('/')[0]) + 1}").rstrip("/")

    # -- gestión del proceso llama-server
    def healthy(self, url: str | None = None) -> bool:
        import requests

        try:
            return self._http.get((url or self.url) + "/health", timeout=3).status_code == 200
        except Exception:
            return False

    def find_binary(self, binary: str | None = None) -> str | None:
        """Prioridad: argumento → llm.server_bin → <carpeta portable>/bin → PATH."""
        exe_name = "llama-server.exe" if os.name == "nt" else "llama-server"
        cands = [binary, self.cfg.get("server_bin") and str(self._abs(self.cfg["server_bin"])),
                 str(self.home / "bin" / exe_name), shutil.which("llama-server")]
        return next((c for c in cands if c and os.path.isfile(c)), None)

    def ensure_running(self, binary: str | None = None, wait: int = 300) -> None:
        if not self.healthy():
            exe = self.find_binary(binary)
            if not exe:
                raise RuntimeError("No se encontró llama-server. Ejecuta: codeforge setup --llama")
            model = self._abs(self.cfg["model_path"])
            if not model.exists():
                raise RuntimeError(f"No existe el modelo {model}. Ejecuta: codeforge setup --model")
            cmd = [exe, "-m", str(model), "--host", "127.0.0.1", "--port", self._port(self.url),
                   "-c", str(self.cfg.get("n_ctx", 16384)), "--jinja"] + placement.llama_args(self.cfg)
            if self.cfg.get("threads"):
                cmd += ["-t", str(self.cfg["threads"])]
            if self.cfg.get("mmproj_path"):
                cmd += ["--mmproj", str(self._abs(self.cfg["mmproj_path"]))]
            for lora in self.cfg.get("lora_paths") or []:  # adaptadores LoRA del modelo de lenguaje
                cmd += ["--lora", str(self._abs(lora))]
            cmd += [str(a) for a in self.cfg.get("extra_args") or []]  # p. ej. los que fija la app Android
            self.proc = self._spawn(cmd, "llama-server.log", self.url, wait)
            atexit.register(self.close)
        if self.embed_url and not self.healthy(self.embed_url):
            emb = self._abs(self.cfg["embed_model_path"])
            exe = self.find_binary(binary)
            if emb.exists() and exe:  # si falla, embed() usa el servidor principal o el respaldo
                try:
                    self.embed_proc = self._spawn([exe, "-m", str(emb), "--host", "127.0.0.1", "--port",
                                                   self._port(self.embed_url), "--embeddings", "-ngl",
                                                   placement.embed_ngl(self.cfg), "-c", "8192", "-ub", "8192"]
                                                  + (["-t", str(self.cfg["threads"])] if self.cfg.get("threads") else []),
                                                  "llama-embed.log", self.embed_url, 180)
                except Exception:  # noqa: BLE001
                    self.embed_proc = None

    @staticmethod
    def _port(url: str) -> str:
        return url.rsplit(":", 1)[-1].split("/")[0]

    def _spawn(self, cmd: list[str], log_name: str, url: str, wait: int) -> subprocess.Popen:
        env = dict(os.environ)
        bindir = os.path.dirname(cmd[0])
        if sys.platform.startswith("linux"):
            env["LD_LIBRARY_PATH"] = bindir + os.pathsep + env.get("LD_LIBRARY_PATH", "")
        elif sys.platform == "darwin":
            env["DYLD_LIBRARY_PATH"] = bindir + os.pathsep + env.get("DYLD_LIBRARY_PATH", "")
        log_path = self.home / "data" / log_name
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(log_path, "ab")
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, cwd=bindir)
        t0 = time.time()
        while time.time() - t0 < wait:
            if self.healthy(url):
                return proc
            if proc.poll() is not None:
                tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
                raise RuntimeError(f"llama-server terminó al arrancar. Últimas líneas de {log_path}:\n{tail}")
            time.sleep(1)
        proc.terminate()
        raise TimeoutError("llama-server no respondió a tiempo")

    def _abs(self, p: str) -> Path:
        pp = Path(p)
        return pp if pp.is_absolute() else (self.home / pp)

    def chat(self, messages, *, schema=None, temperature=None, max_tokens=None) -> str:
        import requests

        body: dict[str, Any] = {
            "messages": messages,
            "temperature": self.cfg.get("temperature", 0.2) if temperature is None else temperature,
            "max_tokens": max_tokens or self.cfg.get("max_tokens", 2048),
            "stream": False,
        }
        if schema is not None:
            body["response_format"] = {"type": "json_object", "schema": schema}
        r = self._http.post(self.url + "/v1/chat/completions", json=body, timeout=self.timeout)
        if r.status_code == 400 and "context" in r.text and "exceed" in r.text:
            raise ContextOverflowError(r.text[:300])
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""

    def embed(self, text: str) -> list[float]:
        import requests

        if self._embed_ok is False:
            return hash_embedding(text)
        try:
            if self._embed_target is None:  # se decide una vez: servidor de embeddings propio o el principal
                self._embed_target = self.embed_url if self.embed_url and self.healthy(self.embed_url) else self.url
            r = self._http.post(self._embed_target + "/embedding", json={"content": text[:8000]}, timeout=60)
            r.raise_for_status()
            data = r.json()
            emb = data[0]["embedding"] if isinstance(data, list) else data["embedding"]
            if emb and isinstance(emb[0], list):  # pooling none -> media
                emb = [sum(c) / len(emb) for c in zip(*emb)]
            self._embed_ok = True
            return emb
        except Exception:
            self._embed_ok = False  # servidor sin --embeddings: respaldo
            return hash_embedding(text)

    def count_tokens(self, text: str) -> int:
        """Tokens exactos según el tokenizador del modelo (endpoint /tokenize de llama-server)."""
        import requests

        r = self._http.post(self.url + "/tokenize", json={"content": text}, timeout=30)
        r.raise_for_status()
        return len(r.json()["tokens"])

    def close(self):
        for p in (self.proc, self.embed_proc):
            if p and p.poll() is None:
                p.terminate()


# ----------------------------------------------------------------- FreeLLMAPI
FREELLMAPI_PORTS = (3001, 31415)  # Docker/servidor · app de escritorio (Windows/macOS)


def freellmapi_settings(cfg: dict) -> dict:
    """Ajustes de FreeLLMAPI (llm.freellmapi) con las variables de entorno FREELLMAPI_URL / FREELLMAPI_API_KEY
    por encima del fichero, para no tener que escribir la clave en config.yaml."""
    f = dict(cfg.get("freellmapi") or {})
    f["url"] = os.environ.get("FREELLMAPI_URL") or f.get("url") or ""
    f["api_key"] = os.environ.get("FREELLMAPI_API_KEY") or f.get("api_key") or ""
    f.setdefault("model", "auto")
    return f


def _v1(url: str) -> str:
    url = url.rstrip("/")
    return url if url.endswith("/v1") else url + "/v1"


class FreeLLMAPI(BaseLLM):
    """Router FreeLLMAPI (https://github.com/tashfeenahmed/freellmapi): un servidor que corre en tu equipo
    y reparte cada petición entre los niveles gratuitos de decenas de proveedores (Groq, Gemini, Mistral,
    OpenRouter, Cerebras…) con una API compatible con OpenAI y una sola clave «freellmapi-…».

    Ojo: el router es local, pero el texto de las peticiones viaja a esos proveedores en la nube."""

    supports_vision = True

    def __init__(self, cfg: dict, home: Path | None = None):
        self.cfg = cfg
        self.fl = freellmapi_settings(cfg)
        self.home = home or Path.cwd()
        self._http = requests_session()
        self.timeout = int(self.fl.get("timeout") or cfg.get("timeout", 600))
        self.model = str(self.fl.get("model") or "auto")
        self.supports_vision = bool(self.fl.get("vision", True))
        self.last_route = ""  # proveedor/modelo que respondió (cabecera X-Routed-Via)
        url = self.fl.get("url") or ""
        self.url = _v1(url) if url else ""
        if self.url:
            check_local(self.url, cfg, what="llm.freellmapi.url")

    @property
    def key(self) -> str:
        return self.fl.get("api_key", "")

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def candidates(self) -> list[str]:
        if self.url:
            return [self.url]
        return [f"http://127.0.0.1:{p}/v1" for p in FREELLMAPI_PORTS]

    def probe(self) -> dict:
        """Estado del router: {'url', 'up', 'auth', 'ready', 'error'}; fija self.url si lo encuentra."""
        last = {"url": self.url or self.candidates()[0], "up": False, "auth": False, "ready": 0,
                "error": "FreeLLMAPI no responde"}
        for base in self.candidates():
            try:
                r = self._http.get(base + "/models", params={"execution_status": "ready"},
                                   headers=self._headers(), timeout=3)
            except Exception as e:  # noqa: BLE001
                last = dict(last, url=base, error=f"FreeLLMAPI no responde en {base} ({type(e).__name__})")
                continue
            if r.status_code in (401, 403):
                self.url = base
                return {"url": base, "up": True, "auth": False, "ready": 0,
                        "error": "FreeLLMAPI responde pero falta la clave unificada o no es válida "
                                 "(llm.freellmapi.api_key o variable FREELLMAPI_API_KEY)"}
            if r.ok:
                self.url = base
                try:
                    ready = len([m for m in r.json().get("data", []) if m.get("execution_status", "ready") == "ready"
                                 and not str(m.get("id", "")).startswith(("auto", "fusion"))])
                except Exception:  # noqa: BLE001
                    ready = 0
                return {"url": base, "up": True, "auth": True, "ready": ready, "error": ""}
            last = dict(last, url=base, error=f"FreeLLMAPI devolvió HTTP {r.status_code} en {base}")
        if not self.url and "no responde" in last["error"]:
            last["error"] = ("FreeLLMAPI no responde (probado en " + " y ".join(self.candidates()) + ")")
        return last

    def healthy(self) -> bool:
        st = self.probe()
        return st["up"] and st["auth"]

    def chat(self, messages, *, schema=None, temperature=None, max_tokens=None) -> str:
        if not self.url:
            st = self.probe()
            if not st["up"]:
                raise ConnectionError(st["error"])
        msgs = list(messages)
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": self.cfg.get("temperature", 0.2) if temperature is None else temperature,
            "max_tokens": max_tokens or self.cfg.get("max_tokens", 2048),
            "stream": False,
        }
        if schema is not None:
            # no todos los proveedores aceptan json_schema: se pide json_object y se describe el esquema
            body["response_format"] = {"type": "json_object"}
            hint = ("Responde SOLO con un objeto JSON válido que cumpla este JSON Schema:\n"
                    + json.dumps(schema, ensure_ascii=False))
            msgs = [{"role": "system", "content": hint}] + msgs
        body["messages"] = msgs
        r = self._http.post(self.url + "/chat/completions", json=body, headers=self._headers(), timeout=self.timeout)
        txt = r.text[:400]
        if r.status_code == 400 and "context" in txt.lower() and any(w in txt.lower() for w in ("exceed", "length", "too long")):
            raise ContextOverflowError(txt)
        if r.status_code in (401, 403):
            raise PermissionError("FreeLLMAPI rechazó la clave unificada: revisa llm.freellmapi.api_key")
        if r.status_code == 400 and schema is not None and "response_format" in txt:
            body.pop("response_format", None)  # proveedor sin modo JSON: basta con la instrucción
            r = self._http.post(self.url + "/chat/completions", json=body, headers=self._headers(), timeout=self.timeout)
        r.raise_for_status()
        self.last_route = r.headers.get("x-routed-via", "")
        return r.json()["choices"][0]["message"].get("content") or ""

    # embeddings: se quedan en local (hash o el llama-server de embeddings) para que la memoria no cambie
    # de dimensión según el proveedor que toque y no se envíe al exterior todo lo que se guarda

    def close(self):
        pass


class FallbackLLM(BaseLLM):
    """Usa FreeLLMAPI y, si no está disponible (no instalado, sin clave, sin conexión, todos los proveedores
    agotados), pasa a llama.cpp local sin interrumpir la tarea."""

    def __init__(self, primary: FreeLLMAPI, local_factory: Callable[[], BaseLLM] | None, home: Path | None = None):
        self.primary = primary
        self._local_factory = local_factory
        self._local: BaseLLM | None = None
        self.active = "freellmapi"
        self.last_error = ""
        self._retry_at = 0.0

    @property
    def supports_vision(self) -> bool:  # type: ignore[override]
        if self.active == "freellmapi":
            return self.primary.supports_vision
        return bool(self._local and self._local.supports_vision)

    def local(self) -> BaseLLM:
        if self._local is None:
            if self._local_factory is None:
                raise RuntimeError("FreeLLMAPI no está disponible y el respaldo local está desactivado "
                                   f"(llm.freellmapi.fallback: false). Motivo: {self.last_error}")
            self._local = self._local_factory()
        return self._local

    def chat(self, messages, *, schema=None, temperature=None, max_tokens=None) -> str:
        if self.active == "freellmapi" or time.time() >= self._retry_at:
            try:
                out = self.primary.chat(messages, schema=schema, temperature=temperature, max_tokens=max_tokens)
                self.active = "freellmapi"
                return out
            except ContextOverflowError:
                raise
            except Exception as e:  # noqa: BLE001
                self.last_error = f"{type(e).__name__}: {e}"[:300]
                self.active = "local"
                self._retry_at = time.time() + 300  # se vuelve a probar FreeLLMAPI dentro de 5 minutos
                print(f"[codeforge] FreeLLMAPI no disponible ({self.last_error}); uso llama.cpp local", file=sys.stderr)
        return self.local().chat(messages, schema=schema, temperature=temperature, max_tokens=max_tokens)

    def embed(self, text: str) -> list[float]:
        if self._local is not None:
            return self._local.embed(text)
        return hash_embedding(text)

    def close(self):
        if self._local is not None and hasattr(self._local, "close"):
            self._local.close()


# ----------------------------------------------------------------- llama-cpp-python
class InprocLLM(BaseLLM):
    def __init__(self, cfg: dict, home: Path | None = None):
        from llama_cpp import Llama  # type: ignore

        home = home or Path.cwd()
        absp = lambda p: str(p if Path(p).is_absolute() else home / p)  # noqa: E731
        self.cfg = cfg
        handler = None
        if cfg.get("mmproj_path"):
            try:
                from llama_cpp.llama_chat_format import Qwen25VLChatHandler as H  # type: ignore
            except Exception:
                from llama_cpp.llama_chat_format import Llava15ChatHandler as H  # type: ignore
            handler = H(clip_model_path=absp(cfg["mmproj_path"]))
            self.supports_vision = True
        loras = cfg.get("lora_paths") or []
        self.llm = Llama(model_path=absp(cfg["model_path"]), n_ctx=cfg.get("n_ctx", 16384),
                         n_gpu_layers=cfg.get("n_gpu_layers", -1), chat_handler=handler, verbose=False,
                         lora_path=absp(loras[0]) if loras else None)
        self.embedder = None
        if cfg.get("embed_model_path"):
            self.embedder = Llama(model_path=absp(cfg["embed_model_path"]), embedding=True, verbose=False)

    def chat(self, messages, *, schema=None, temperature=None, max_tokens=None) -> str:
        kw: dict[str, Any] = dict(
            messages=messages,
            temperature=self.cfg.get("temperature", 0.2) if temperature is None else temperature,
            max_tokens=max_tokens or self.cfg.get("max_tokens", 2048),
        )
        if schema is not None:
            kw["response_format"] = {"type": "json_object", "schema": schema}
        out = self.llm.create_chat_completion(**kw)
        return out["choices"][0]["message"]["content"] or ""

    def embed(self, text: str) -> list[float]:
        if not self.embedder:
            return hash_embedding(text)
        e = self.embedder.embed(text[:8000])
        if e and isinstance(e[0], list):
            e = [sum(c) / len(e) for c in zip(*e)]
        return e


# ----------------------------------------------------------------- mock
class MockLLM(BaseLLM):
    """Devuelve respuestas de una lista o de una función (para tests)."""

    supports_vision = True

    def __init__(self, script: list[str | dict] | Callable[[list[Message]], str | dict] | None = None):
        self.script = script if script is not None else []
        self.calls: list[list[Message]] = []

    def chat(self, messages, *, schema=None, temperature=None, max_tokens=None) -> str:
        self.calls.append(messages)
        if callable(self.script):
            out = self.script(messages)
        elif self.script:
            out = self.script.pop(0)
        else:
            out = {"thought": "fin", "action": "finish", "args": {"answer": "ok"}}
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)


def uses_llama_server(cfg) -> bool:
    """llama-server se usa con backend server y también como respaldo de freellmapi."""
    return (cfg.get_path("llm.backend") if hasattr(cfg, "get_path") else cfg["llm"].get("backend")) in ("server", "freellmapi")


def local_llm(llm_cfg: dict, home: Path | None = None) -> BaseLLM:
    """llama.cpp en esta máquina (llama-server o llama-cpp-python)."""
    if llm_cfg.get("local_backend", "server") == "inproc":
        return InprocLLM(llm_cfg, home)
    srv = ServerLLM(llm_cfg, home)
    srv.ensure_running()
    return srv


def build_llm(cfg, home: Path | None = None) -> BaseLLM:
    llm_cfg = cfg["llm"]
    backend = llm_cfg.get("backend", "freellmapi")
    if backend == "mock":
        return MockLLM()
    if backend == "inproc":
        return InprocLLM(llm_cfg, home)
    offline = bool(cfg.get("offline")) if hasattr(cfg, "get") else False
    if backend == "freellmapi" and not offline:
        fl = freellmapi_settings(llm_cfg)
        primary = FreeLLMAPI(llm_cfg, home)
        factory = (lambda: local_llm(llm_cfg, home)) if fl.get("fallback", True) else None
        llm = FallbackLLM(primary, factory, home)
        st = primary.probe()
        if not (st["up"] and st["auth"]):
            llm.last_error = st["error"]
            if factory is None:
                raise RuntimeError(st["error"])
            llm.active, llm._retry_at = "local", time.time() + 300
            print(f"[codeforge] {st['error']}; uso llama.cpp local", file=sys.stderr)
            try:
                llm.local()  # se arranca ya, mientras la interfaz dice «Cargando modelo»
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"{st['error']}. Y el respaldo local tampoco arranca: {e}") from e
        return llm
    # backend "server", o "freellmapi" con offline: true (sin conexión = solo modelos locales)
    srv = ServerLLM(llm_cfg, home)
    srv.ensure_running()
    return srv
