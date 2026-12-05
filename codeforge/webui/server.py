"""WebUI de CodeForge: uso y configuración desde el navegador.

Servidor HTTP de la librería estándar (sin dependencias) + página única.
  python -m codeforge webui              -> http://127.0.0.1:7860
  python -m codeforge webui --host 0.0.0.0 --token SECRETO   (acceso en red local, con token)

Funciones: lanzar/parar tareas con progreso en vivo (SSE), adjuntar imágenes,
responder confirmaciones de seguridad y preguntas del agente, editar config.yaml,
ver herramientas y su código, memoria aprendida, historial y explorar el workspace.
"""
from __future__ import annotations

import json
import mimetypes
import threading
import time
import traceback
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from codeforge.config import Config

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

STATIC = Path(__file__).parent / "static"
BUILTIN_THEMES = Path(__file__).parent / "themes"
THEME_EFFECTS = ("grid", "glow", "corners", "caps", "scanlines")  # efectos predefinidos (CSS fijo en la página)
THEME_VARS = ("bg", "panel", "panel2", "ink", "mute", "line", "acc", "acc-ink", "ok", "bad", "warn", "info", "purple")
_COLOR_RE = __import__("re").compile(r"^(#[0-9a-fA-F]{3,8}|(rgb|rgba|hsl|hsla|oklch)\([0-9.,%\s/a-z-]+\)|[a-z]+)$")
_FONT_RE = __import__("re").compile(r'^[\w\s",.\'-]+$')


def _clean_theme(data: dict, source: str) -> dict:
    """Valida un tema y descarta cualquier valor que no sea un color o una lista de fuentes
    (los valores acaban en CSS: así no se puede inyectar nada)."""
    name = str(data.get("name", "")).strip()
    if not name.replace("-", "").replace("_", "").isalnum():
        raise ValueError("nombre de tema inválido")
    out = {"name": name, "label": str(data.get("label") or name)[:40],
           "description": str(data.get("description", ""))[:200], "source": source, "fonts": {}}
    for mode in ("light", "dark"):
        vals = data.get(mode)
        if isinstance(vals, dict):
            bad = [k for k in THEME_VARS if not _COLOR_RE.match(str(vals.get(k, "")).strip())]
            if bad:
                raise ValueError(f"'{mode}': colores ausentes o no válidos: {', '.join(bad)}")
            out[mode] = {k: str(vals[k]).strip() for k in THEME_VARS}
    if "light" not in out and "dark" not in out:
        raise ValueError("el tema necesita colores en 'light' y/o 'dark'")
    for k in ("sans", "mono"):
        f = str((data.get("fonts") or {}).get(k, "")).strip()
        if f and _FONT_RE.match(f):
            out["fonts"][k] = f[:200]
    out["effects"] = [e for e in (data.get("effects") or []) if e in THEME_EFFECTS]
    for k in ("radius", "radius_sm"):
        try:
            out[k] = max(0, min(24, int(data.get(k, 12 if k == "radius" else 8))))
        except (TypeError, ValueError):
            out[k] = 12 if k == "radius" else 8
    return out


def _prompt_llm(cfg):
    """Modelo de lenguaje para traducir prompts de imagen (solo si llama-server ya está en marcha)."""
    from codeforge.llm import FreeLLMAPI, ServerLLM, uses_llama_server

    if cfg.get_path("llm.backend") == "freellmapi" and not cfg.get_path("offline", False):
        fl = FreeLLMAPI(cfg["llm"], cfg.home)
        if fl.healthy():
            return fl
    if not uses_llama_server(cfg):
        return None
    llm = ServerLLM(cfg["llm"], cfg.home)
    return llm if llm.healthy() else None


def set_yaml_values(text: str, values: dict) -> str:
    """Cambia claves ``seccion.clave`` (o ``seccion.sub.clave``, a cualquier profundidad) de un YAML
    conservando comentarios y orden. Si la clave o alguna sección no existen, las añade."""
    import re

    lines = text.splitlines()
    for dotted, val in values.items():
        parts = dotted.split(".")
        scalar = yaml.safe_dump(val, default_flow_style=True, allow_unicode=True, width=1 << 20).strip()
        scalar = scalar[:-4].rstrip() if scalar.endswith("\n...") or scalar.endswith(" ...") else scalar
        if scalar.endswith("..."):
            scalar = scalar[:-3].rstrip()
        start, end = -1, len(lines)  # bloque actual (líneas start+1 .. end-1); -1 = documento entero
        for depth, key in enumerate(parts):
            ind = "  " * depth
            last = depth == len(parts) - 1
            rx = re.compile(rf"^{ind}{re.escape(key)}:(\s*)([^#\n]*?)(\s+#.*)?$")
            found = None
            for i in range(start + 1, end):
                m = rx.match(lines[i])
                if m:
                    found = (i, m)
                    break
            if last:
                if found:
                    i, m = found
                    lines[i] = f"{ind}{key}: {scalar}" + (m.group(3) or "")
                else:
                    pos = end if depth == 0 else start + 1
                    lines.insert(pos, f"{ind}{key}: {scalar}")
                break
            if found is None:
                pos = end if depth == 0 else start + 1
                new_lines = ([""] if depth == 0 and lines and lines[-1].strip() else []) + [f"{ind}{key}:"]
                lines[pos:pos] = new_lines
                start = pos + len(new_lines) - 1
            else:
                start = found[0]
                if found[1].group(2).strip():  # «clave: {a: 1}» en una línea: se pasa a bloque
                    try:
                        inline = yaml.safe_load(found[1].group(2)) or {}
                    except Exception:  # noqa: BLE001
                        inline = {}
                    sub = ["  " * (depth + 1) + f"{k}: " + yaml.safe_dump(v, default_flow_style=True, allow_unicode=True,
                                                                         width=1 << 20).strip().removesuffix("...").strip()
                           for k, v in (inline.items() if isinstance(inline, dict) else [])]
                    lines[start] = f"{ind}{key}:" + (found[1].group(3) or "")
                    lines[start + 1:start + 1] = sub
            child = "  " * (depth + 1)
            end = start + 1
            while end < len(lines) and (not lines[end].strip() or lines[end].startswith(child)
                                        or (lines[end].lstrip().startswith("#") and depth == 0
                                            and lines[end].startswith((" ", "\t")))):
                end += 1
            while end > start + 1 and not lines[end - 1].strip():  # no comerse las líneas en blanco finales
                end -= 1
    out = "\n".join(lines) + "\n"
    yaml.safe_load(out)  # debe seguir siendo YAML válido
    return out


def load_themes(cfg: Config) -> dict:
    themes: dict[str, dict] = {}
    errors: dict[str, str] = {}
    user_dir = cfg.resolve(cfg.get_path("webui.themes_dir", "data/themes"))
    for folder, source in ((BUILTIN_THEMES, "builtin"), (user_dir, "user")):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.json")):
            try:
                t = _clean_theme(json.loads(f.read_text(encoding="utf-8")), source)
                themes[t["name"]] = t
            except Exception as e:  # noqa: BLE001
                errors[f.name] = str(e)
    default = cfg.get_path("webui.theme", "forja")
    order = ["forja", "grafito", "fiordo", "papel", "terminal", "holograma", "contraste"]
    ordered = sorted(themes.values(), key=lambda t: (t["source"] == "user",
                                                    order.index(t["name"]) if t["name"] in order else 99, t["label"]))
    return {"themes": ordered, "default": default if default in themes else "forja",
            "mode": cfg.get_path("webui.theme_mode", "auto"), "errors": errors, "user_dir": str(user_dir)}


def _rel(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


class Runner:
    """Mantiene el agente, la tarea en curso y el flujo de eventos para la UI."""

    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.lock = threading.Lock()
        self.events: list[dict] = []
        self.cond = threading.Condition()
        self.pending: dict[str, dict] = {}
        self.agent = None
        self.ctx = None
        self.thread: threading.Thread | None = None
        self.task: dict | None = None
        self.mock_llm = None  # inyectable en tests
        self.chat_lock = threading.Lock()
        self._chat = None
        self._graph = None  # grafo sin modelo cargado (solo gestión)
        self.model_jobs: dict = {}  # descargas de modelos en curso

    # ------------------------------------------------------------ eventos
    def emit(self, kind: str, data) -> None:
        with self.cond:
            self.events.append({"id": len(self.events), "ts": time.time(), "kind": kind, "data": data})
            if len(self.events) > 5000:
                self.events = self.events[-4000:]
                for i, e in enumerate(self.events):
                    e["id"] = i
            self.cond.notify_all()

    def wait_events(self, since: int, timeout: float = 15) -> list[dict]:
        with self.cond:
            if not any(e["id"] >= since for e in self.events):
                self.cond.wait(timeout)
            return [e for e in self.events if e["id"] >= since]

    # ------------------------------------------------------------ preguntas
    def _question(self, kind: str, text: str, timeout: float = 600):
        qid = uuid.uuid4().hex[:10]
        ev = threading.Event()
        self.pending[qid] = {"event": ev, "answer": None}
        self.emit(kind, {"id": qid, "text": text})
        ev.wait(timeout)
        ans = self.pending.pop(qid, {}).get("answer")
        self.emit("answered", {"id": qid, "answer": ans})
        return ans

    def confirm(self, text: str) -> bool:
        return bool(self._question("confirm", text))

    def ask(self, text: str) -> str:
        ans = self._question("ask", text)
        return ans if isinstance(ans, str) and ans else "(sin respuesta: decide tú la opción más razonable)"

    def answer(self, qid: str, value) -> bool:
        p = self.pending.get(qid)
        if not p:
            return False
        p["answer"] = value
        p["event"].set()
        return True

    # ------------------------------------------------------------ agente
    def load_cfg(self) -> Config:
        return Config.load(self.config_path)

    def ensure_agent(self):
        if self.agent is not None:
            return self.agent
        from codeforge.agent import Agent, Context
        from codeforge.llm import build_llm

        cfg = self.load_cfg()
        self.emit("status", {"text": f"Cargando modelo ({cfg.get_path('llm.backend')})…"})
        llm = self.mock_llm or build_llm(cfg, cfg.home)
        self.ctx = Context(cfg, llm, ask=self.ask, confirm=self.confirm)
        self.agent = Agent(self.ctx, on_event=self.emit)
        self.emit("status", {"text": "Modelo listo"})
        return self.agent

    def reset(self) -> None:
        """Descarta el agente para que la próxima tarea use la configuración nueva."""
        if self.running():
            raise RuntimeError("Hay una tarea en curso")
        if self.chat_lock.locked():
            raise RuntimeError("El chat está respondiendo")
        if self.ctx:
            self.ctx.close()
            if hasattr(self.ctx.llm, "close"):
                self.ctx.llm.close()
        if self._graph:
            self._graph.close()
        self.agent = self.ctx = self._chat = self._graph = None

    def knowledge(self) -> dict:
        """Tamaño de lo aprendido (para el avatar), con caché de 20 s."""
        now = time.time()
        cached = getattr(self, "_knowledge", None)
        if cached and now - cached[0] < 20:
            return cached[1]
        out = {"lessons": 0, "skills": 0, "episodes": 0}
        try:
            if self.ctx:
                db = self.ctx.memory.db
            else:
                import sqlite3

                cfg = self.load_cfg()
                path = cfg.resolve(cfg.get_path("memory.db"))
                db = sqlite3.connect(f"file:{path}?mode=ro", uri=True) if path.exists() else None
            if db is not None:
                for table in out:
                    out[table] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        except Exception:  # noqa: BLE001
            pass
        self._knowledge = (now, out)
        return out

    # ------------------------------------------------------------ chat y grafo
    def chat(self):
        if self._chat is None or self.ctx is None:
            from codeforge.chat import ChatSession

            self.ensure_agent()
            self._chat = ChatSession(self.ctx, self.emit)
        return self._chat

    def chat_send(self, conv, text: str) -> dict:
        if not self.chat_lock.acquire(blocking=False):
            raise RuntimeError("Ya estoy respondiendo otro mensaje")
        try:
            self.emit("chat_start", {"conv": conv})
            return self.chat().send(conv, text)
        except Exception as e:
            self.emit("chat_error", {"conv": conv, "error": f"{type(e).__name__}: {e}"})
            raise
        finally:
            self.chat_lock.release()

    def graph(self):
        """Grafo del agente; si el modelo no se puede cargar, uno de solo gestión."""
        if self.ctx is None and self._graph is None:
            try:
                self.ensure_agent()
            except Exception:  # noqa: BLE001
                from codeforge.kgraph import KnowledgeGraph
                from codeforge.llm import hash_embedding

                cfg = self.load_cfg()
                self._graph = KnowledgeGraph(cfg.resolve(cfg.get_path("memory.db")), hash_embedding)
        return self.ctx.graph if self.ctx else self._graph

    def models(self):
        from codeforge.models import ModelManager

        mm = ModelManager(self.load_cfg(), self.config_path, self.emit)
        mm.jobs = self.model_jobs
        return mm

    def apply_models(self) -> dict:
        """Reinicia llama-server con los modelos activos y recarga el agente en segundo plano."""
        from codeforge.models import restart_llm

        self.reset()
        r = restart_llm(self.load_cfg())

        def load():
            try:
                self.ensure_agent()
            except Exception as e:  # noqa: BLE001
                self.emit("status", {"text": f"No se pudo cargar el modelo: {e}"})

        threading.Thread(target=load, daemon=True).start()
        return {"ok": True, **r}

    def memmanager(self):
        if self.ctx is None:
            self.ensure_agent()
        return self.ctx.memmanager

    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self, goal: str, images: list[str]) -> dict:
        with self.lock:
            if self.running():
                raise RuntimeError("Ya hay una tarea en curso")
            self.task = {"goal": goal, "started": time.time(), "status": "running"}
            self.thread = threading.Thread(target=self._run, args=(goal, images), daemon=True)
            self.thread.start()
        return self.task

    def _run(self, goal: str, images: list[str]) -> None:
        self.emit("task_start", {"goal": goal, "images": images})
        try:
            agent = self.ensure_agent()
            agent.ctx.extras["stop"] = False
            agent.ctx.touched_files.clear()
            st = agent.run(goal, images=images)
            result = {"status": st["status"], "steps": st["step"], "answer": st.get("answer") or st.get("summary", ""),
                      "files": sorted(_rel(f, agent.ctx.workspace) for f in agent.ctx.touched_files), "checkpoint": st.get("checkpoint")}
        except Exception as e:
            result = {"status": "error", "answer": f"{type(e).__name__}: {e}", "trace": traceback.format_exc(limit=6)}
        if self.task:
            self.task.update(status=result["status"], finished=time.time())
        self.emit("task_end", result)

    def stop(self) -> None:
        if self.ctx:
            self.ctx.extras["stop"] = True
        for qid in list(self.pending):  # libera preguntas pendientes denegándolas
            self.answer(qid, False)
        self.emit("status", {"text": "Deteniendo tras el paso actual…"})


# ======================================================================== HTTP
def make_handler(runner: Runner, token: str | None):
    class H(BaseHTTPRequestHandler):
        server_version = "CodeForgeWebUI/1.0"

        def log_message(self, *a):  # silencioso
            pass

        # -------------------------------------------------------- utilidades
        def _q(self) -> dict:
            return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}

        def _auth(self) -> bool:
            if not token:
                return True
            got = self.headers.get("X-Token") or self._q().get("token")
            cookie = self.headers.get("Cookie", "")
            if got == token or f"cf_token={token}" in cookie:
                return True
            self._json({"error": "token requerido"}, 401)
            return False

        def _json(self, obj, code: int = 200) -> None:
            b = json.dumps(obj, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def _file(self, p: Path, ctype: str | None = None) -> None:
            data = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype or mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length", 0))
            if n > 50 * 1024 * 1024:
                raise ValueError("Cuerpo demasiado grande")
            return self.rfile.read(n) if n else b""

        def _workspace(self) -> Path:
            cfg = runner.load_cfg()
            ws = cfg.resolve(cfg.get_path("workspace.root"))
            ws.mkdir(parents=True, exist_ok=True)
            return ws

        def _safe_path(self, rel: str) -> Path:
            ws = self._workspace().resolve()
            p = (ws / (rel or ".")).resolve()
            if p != ws and ws not in p.parents:
                raise PermissionError("Ruta fuera del workspace")
            return p

        # -------------------------------------------------------- GET
        def do_GET(self):
            route = urllib.parse.urlparse(self.path).path
            try:
                if route in ("/", "/index.html"):
                    return self._file(STATIC / "index.html", "text/html; charset=utf-8")
                if not self._auth():
                    return
                q = self._q()
                if route == "/api/events":
                    return self._sse(int(q.get("since", 0)))
                if route == "/api/status":
                    return self._json(self._status())
                if route == "/api/config":
                    p = runner.config_path
                    text = p.read_text(encoding="utf-8") if p.exists() else ""
                    return self._json({"path": str(p), "yaml": text, "effective": runner.load_cfg()})
                if route == "/api/placement":
                    from codeforge import placement

                    cfg = runner.load_cfg()
                    return self._json({"components": placement.describe(cfg), "hardware": self._hardware(cfg),
                                       "accel": cfg.get_path("android.accel", "auto"),
                                       "autotune": cfg.get_path("android.autotune", "auto")})
                if route == "/api/avatar":
                    p = self._avatar_path()
                    if not p:
                        return self._json({"error": "sin avatar propio"}, 404)
                    return self._file(p)
                if route == "/api/themes":
                    return self._json(load_themes(runner.load_cfg()))
                if route == "/api/tools":
                    return self._json(self._tools())
                if route == "/api/tool_source":
                    return self._json(self._tool_source(q.get("name", "")))
                if route == "/api/memory":
                    return self._json(self._memory())
                if route == "/api/chat":
                    return self._json(self._chat_get(q))
                if route == "/api/graph":
                    return self._json(self._graph_get(q))
                if route == "/api/models":
                    return self._json(self._models_get(q))
                if route == "/api/tool_catalog":
                    return self._json(self._tool_catalog())
                if route == "/api/files":
                    return self._json(self._files(q.get("path", "")))
                if route == "/api/file":
                    p = self._safe_path(q.get("path", ""))
                    if q.get("raw"):
                        return self._file(p)
                    if p.stat().st_size > 2_000_000:
                        return self._json({"error": "Fichero demasiado grande para mostrarlo"}, 413)
                    return self._json({"path": q.get("path"), "content": p.read_text(encoding="utf-8", errors="replace")})
                if route == "/api/image":
                    p = Path(q.get("path", "")).resolve()
                    ws = self._workspace().resolve()
                    if ws not in p.parents or p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                        return self._json({"error": "no permitido"}, 403)
                    return self._file(p)
                self._json({"error": "no encontrado"}, 404)
            except Exception as e:
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def _sse(self, since: int) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    evs = runner.wait_events(since)
                    for e in evs:
                        self.wfile.write(f"id: {e['id']}\ndata: {json.dumps(e, ensure_ascii=False, default=str)}\n\n".encode())
                        since = e["id"] + 1
                    if not evs:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        # -------------------------------------------------------- POST
        def do_POST(self):
            route = urllib.parse.urlparse(self.path).path
            if not self._auth():
                return
            try:
                if route == "/api/upload":
                    name = Path(urllib.parse.unquote(self.headers.get("X-Filename", "upload.png"))).name
                    dest = self._workspace() / ".codeforge" / "uploads" / f"{int(time.time())}_{name}"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(self._body())
                    return self._json({"path": str(dest), "name": name})
                data = json.loads(self._body() or b"{}")
                if route == "/api/run":
                    goal = (data.get("goal") or "").strip()
                    if not goal:
                        return self._json({"error": "Escribe una tarea"}, 400)
                    return self._json(runner.start(goal, data.get("images") or []))
                if route == "/api/stop":
                    runner.stop()
                    return self._json({"ok": True})
                if route == "/api/answer":
                    return self._json({"ok": runner.answer(data["id"], data.get("value"))})
                if route == "/api/config":
                    return self._json(self._save_config(data))
                if route == "/api/theme":
                    return self._json(self._save_theme(data))
                if route == "/api/start_server":
                    return self._json(self._start_llm())
                if route == "/api/file":
                    p = self._safe_path(data["path"])
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(data.get("content", ""), encoding="utf-8")
                    return self._json({"ok": True})
                if route == "/api/plugin":
                    return self._json(self._plugin_action(data))
                if route == "/api/chat":
                    return self._json(self._chat_post(data))
                if route == "/api/graph":
                    return self._json(self._graph_post(data))
                if route == "/api/models":
                    return self._json(self._models_post(data))
                self._json({"error": "no encontrado"}, 404)
            except Exception as e:
                self._json({"error": f"{type(e).__name__}: {e}"}, 400)

        # -------------------------------------------------------- lógica
        def _status(self) -> dict:
            cfg = runner.load_cfg()
            healthy, fl = None, None
            from codeforge.llm import FreeLLMAPI, ServerLLM, uses_llama_server

            if uses_llama_server(cfg):
                healthy = ServerLLM(cfg["llm"], cfg.home).healthy()
            if cfg.get_path("llm.backend") == "freellmapi":
                if cfg.get_path("offline", False):
                    fl = {"up": False, "auth": False, "ready": 0, "url": "", "error": "offline: true (solo modelos locales)"}
                else:
                    try:
                        fl = FreeLLMAPI(cfg["llm"], cfg.home).probe()
                    except Exception as e:  # noqa: BLE001
                        fl = {"up": False, "auth": False, "ready": 0, "url": "", "error": str(e)}
                llm = runner.ctx.llm if runner.ctx else None
                fl["active"] = getattr(llm, "active", None)
                fl["route"] = getattr(getattr(llm, "primary", None), "last_route", "")
            model = cfg.resolve(cfg.get_path("llm.model_path"))
            return {"backend": cfg.get_path("llm.backend"), "server_url": cfg.get_path("llm.server_url"),
                    "server_up": healthy, "freellmapi": fl, "model": model.name, "model_exists": model.exists(),
                    "vision": bool(cfg.get_path("llm.mmproj_path")), "safety": cfg.get_path("safety.mode"),
                    "sandbox": runner.ctx.sandbox.backend if runner.ctx else cfg.get_path("sandbox.mode"),
                    "sandbox_info": runner.ctx.sandbox.describe() if runner.ctx else None,
                    "workspace": str(self._workspace()),
                    "agent_loaded": runner.agent is not None, "running": runner.running(), "task": runner.task,
                    "last_event": len(runner.events), "knowledge": runner.knowledge(),
                    "avatar": "/api/avatar" if self._avatar_path() else None, "hardware": self._hardware(cfg)}

        @staticmethod
        def _hardware(cfg) -> dict | None:
            """Hardware que detecta la app Android al arrancar (data/hardware.json)."""
            try:
                return json.loads((cfg.home / "data" / "hardware.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None

        def _save_config(self, data: dict) -> dict:
            if yaml is None:
                raise RuntimeError("PyYAML no instalado")
            if "yaml" in data:
                text = data["yaml"]
                parsed = yaml.safe_load(text) or {}
                if not isinstance(parsed, dict):
                    raise ValueError("El YAML debe ser un diccionario")
            else:  # cambios por formulario: {"set": {"llm.temperature": 0.3, ...}}, conservando comentarios
                p = runner.config_path
                text = p.read_text(encoding="utf-8") if p.exists() else ""
                text = set_yaml_values(text, data.get("set", {}))
            p = runner.config_path
            if p.exists():
                p.with_suffix(".yaml.bak").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            p.write_text(text, encoding="utf-8")
            reloaded = False
            if not runner.running():
                runner.reset()
                reloaded = True
            return {"ok": True, "reloaded": reloaded,
                    "note": "" if reloaded else "Se aplicará al terminar la tarea en curso"}

        def _avatar_path(self) -> Path | None:
            cfg = runner.load_cfg()
            val = cfg.get_path("webui.avatar", "")
            if not val:
                return None
            p = cfg.resolve(str(Path(str(val)).expanduser()))
            ok = p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg") and p.is_file()
            return p if ok and p.stat().st_size < 5_000_000 else None

        def _save_theme(self, data: dict) -> dict:
            """Guarda el tema por defecto en config.yaml sin recargar el agente."""
            if yaml is None:
                raise RuntimeError("PyYAML no instalado")
            names = {t["name"] for t in load_themes(runner.load_cfg())["themes"]}
            theme, mode = data.get("theme"), data.get("mode", "auto")
            if theme not in names or mode not in ("auto", "light", "dark"):
                raise ValueError("tema o modo desconocido")
            p = runner.config_path
            text = p.read_text(encoding="utf-8") if p.exists() else ""
            p.write_text(set_yaml_values(text, {"webui.theme": theme, "webui.theme_mode": mode}), encoding="utf-8")
            return {"ok": True}

        def _start_llm(self) -> dict:
            from codeforge.llm import ServerLLM

            cfg = runner.load_cfg()
            srv = ServerLLM(cfg["llm"], cfg.home)
            srv.ensure_running()
            return {"ok": True, "url": srv.url}

        def _registry(self):
            if runner.ctx:
                return runner.ctx.registry
            from codeforge.tools.base import ToolRegistry

            cfg = runner.load_cfg()
            return ToolRegistry(cfg.resolve(cfg.get_path("tools.user_dir"))).load_all()

        def _tools(self) -> dict:
            reg = self._registry()
            reg.refresh()
            stats = runner.ctx.memory.tool_stats() if runner.ctx else self._mem().tool_stats()
            manifest_p = reg.user_dir / "_manifest.json"
            manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {}
            tools = [{"name": s.name, "description": s.description, "signature": s.signature(), "scope": s.scope,
                      "tags": s.tags,
                      "source": "builtin" if s.source == "builtin" else Path(s.source).stem,
                      "stats": stats.get(s.name)} for s in sorted(reg.tools.values(), key=lambda s: s.name)]
            return {"tools": tools, "plugins": manifest, "load_errors": reg.load_errors}

        def _tool_source(self, name: str) -> dict:
            import inspect

            reg = self._registry()
            plugin = reg.user_dir / f"{name}.py"
            if plugin.exists():
                return {"name": name, "source": plugin.read_text(encoding="utf-8"), "plugin": True}
            spec = reg.get(name)
            if not spec:
                return {"error": "no existe"}
            if spec.source != "builtin":
                return {"name": name, "source": Path(spec.source).read_text(encoding="utf-8"), "plugin": True}
            return {"name": name, "source": Path(inspect.getsourcefile(spec.fn)).read_text(encoding="utf-8"),
                    "plugin": False}

        def _plugin_action(self, data: dict) -> dict:
            reg = self._registry()
            ctx = runner.ctx
            if ctx is None:
                raise RuntimeError("Carga el agente (lanza una tarea) antes de gestionar plugins desde la UI")
            res = reg.call(data["action"], ctx, data.get("args", {}))
            return {"ok": res.ok, "output": res.as_text(), "error": res.error}

        def _mem(self):
            from codeforge.llm import hash_embedding
            from codeforge.memory import Memory

            cfg = runner.load_cfg()
            return Memory(cfg.resolve(cfg.get_path("memory.db")), hash_embedding)

        def _memory(self) -> dict:
            m = runner.ctx.memory if runner.ctx else self._mem()
            lessons = m._exec("SELECT id, text, score, uses, tags FROM lessons ORDER BY score DESC LIMIT 200").fetchall()
            skills = m._exec("SELECT name, description, steps, successes, failures FROM skills ORDER BY successes DESC").fetchall()
            eps = m._exec("SELECT ts, goal, status, summary, steps FROM episodes ORDER BY id DESC LIMIT 50").fetchall()
            return {
                "lessons": [{"id": i, "text": t, "score": round(s, 2), "uses": u, "tags": json.loads(g or "[]")}
                            for i, t, s, u, g in lessons],
                "skills": [{"name": n, "description": d, "steps": json.loads(st), "ok": o, "ko": k}
                           for n, d, st, o, k in skills],
                "episodes": [{"ts": ts, "goal": g, "status": s, "summary": sm, "steps": n} for ts, g, s, sm, n in eps],
                "tool_stats": m.tool_stats(), "facts": m.get_facts(),
            }

        # -------------------------------------------------------- chat
        def _chat_get(self, q: dict) -> dict:
            mm = runner.memmanager()
            out = {"conversations": mm.conversations(), "busy": runner.chat_lock.locked()}
            if q.get("conv"):
                conv = int(q["conv"])
                out["info"] = mm.info(conv)
                out["messages"] = [m for m in mm.messages(conv) if not m["meta"].get("hidden")]
            return out

        def _chat_post(self, data: dict) -> dict:
            from codeforge.chat import conversation_export

            act = data.get("action", "send")
            if act == "send":
                return runner.chat_send(data.get("conv"), data.get("text", ""))
            mm = runner.memmanager()
            if act == "new":
                return {"conv": mm.new_conversation(data.get("title") or "Nueva conversación")}
            conv = int(data["conv"])
            if act == "rename":
                mm.rename(conv, data.get("title", ""))
            elif act == "delete":
                mm.delete(conv)
            elif act == "export":
                return {"markdown": conversation_export(mm, conv)}
            elif act == "learn":  # aprende de toda la conversación
                text = "\n".join(m["content"] for m in mm.messages(conv) if m["role"] == "user")
                return runner.chat().learn(text, f"chat:{conv}")
            else:
                raise ValueError(f"acción desconocida: {act}")
            return {"ok": True}

        # -------------------------------------------------------- grafo
        def _graph_get(self, q: dict) -> dict:
            g = runner.graph()
            if q.get("node"):
                nid = int(q["node"])
                node = g.get_node(nid)
                if not node:
                    raise KeyError("no existe el nodo")
                return {"node": node, "edges": g.edges_of(nid), "neighbors": g.neighbors(nid, int(q.get("depth", 1)))}
            if q.get("search"):
                return {"results": g.search(q["search"], int(q.get("k", 20)))}
            return g.snapshot(q.get("q", ""), int(q.get("limit", 300)))

        def _graph_post(self, data: dict) -> dict:
            g = runner.graph()
            act = data.get("action")
            if act == "add_node":
                return {"id": g.add_node(data["label"], data.get("type", "concepto"), data.get("content", ""),
                                         "manual", float(data.get("weight", 1.0)))}
            if act == "update_node":
                return g.update_node(int(data["id"]), **{k: data[k] for k in ("label", "type", "content", "weight") if k in data})
            if act == "delete_node":
                g.delete_node(int(data["id"]))
                return {"ok": True}
            if act == "add_edge":
                return {"id": g.add_edge(data["src"], data["dst"], data.get("relation") or "relacionado_con",
                                         float(data.get("weight", 1.0)))}
            if act == "delete_edge":
                g.delete_edge(int(data["id"]))
                return {"ok": True}
            if act == "merge":
                return g.merge_nodes(int(data["keep"]), int(data["remove"]))
            if act == "export":
                return g.export()
            if act == "import":
                payload = data.get("data")
                return g.import_data(json.loads(payload) if isinstance(payload, str) else payload)
            if act == "import_memory":
                mem = runner.ctx.memory if runner.ctx else self._mem()
                return g.import_memory(mem)
            if act == "prune":
                return {"removed": g.prune(float(data.get("min_weight", 0.3)))}
            if act == "reembed":
                return {"nodes": g.reembed()}
            if act == "clear":
                if data.get("confirm") != "BORRAR":
                    raise ValueError("Confirma escribiendo BORRAR")
                g.clear()
                return {"ok": True}
            if act == "learn":  # extrae conocimiento de un texto con el modelo
                text = data.get("text", "")
                return runner.chat().learn(text, "manual") if len(text) < 20000 else runner.chat().ingest(text, data.get("title"))
            raise ValueError(f"acción desconocida: {act}")

        # -------------------------------------------------------- modelos
        def _models_get(self, q: dict) -> dict:
            mm = runner.models()
            if q.get("hf"):
                return {"files": mm.hf_files(q["hf"])}
            if q.get("search"):
                return {"results": mm.hf_search(q["search"], q.get("kind", ""))}
            models = mm.scan()
            return {"models": models, "summary": mm.summary(models), "jobs": list(runner.model_jobs.values())}

        def _models_post(self, data: dict) -> dict:
            mm = runner.models()
            act = data.get("action")
            if act == "activate":
                return mm.activate(data["path"], data.get("role") or None, float(data.get("weight", 1.0)))
            if act == "deactivate":
                return mm.deactivate(data["role"], data.get("path"))
            if act == "weight":
                return mm.set_lora_weight(data["path"], float(data["weight"]))
            if act == "meta":
                return mm.set_meta(data["path"], data.get("kind"), data.get("alias"), data.get("notes"))
            if act == "delete":
                if data.get("confirm") != "BORRAR":
                    raise ValueError("Confirma escribiendo BORRAR")
                return mm.delete(data["path"])
            if act == "add_folder":
                return mm.add_folder(data["folder"])
            if act == "remove_folder":
                return mm.remove_folder(data["folder"])
            if act == "import":
                return mm.import_file(data["src"], data.get("kind") or None, bool(data.get("move")))
            if act == "download":
                return mm.download(data.get("url", ""), data.get("repo", ""), data.get("filename", ""), data.get("kind", ""))
            if act == "apply":
                return runner.apply_models()
            if act == "generate":
                ws = self._workspace()
                out = ws / "imagenes" / f"{time.strftime('%Y%m%d-%H%M%S')}.png"
                r = mm.generate_image(data["prompt"], out, negative=data.get("negative", ""),
                                      steps=int(data.get("steps") or 0), seed=int(data.get("seed", -1)),
                                      llm=runner.ctx.llm if runner.ctx else _prompt_llm(mm.cfg))
                return dict(r, path=str(out), rel=_rel(str(out), ws))
            raise ValueError(f"acción desconocida: {act}")

        def _tool_catalog(self) -> dict:
            reg = self._registry()
            cats: dict[str, list] = {}
            for s in sorted(reg.tools.values(), key=lambda s: s.name):
                if "ia" in s.tags:
                    cats.setdefault(s.tags[1] if len(s.tags) > 1 else "ia", []).append(s.name)
            return {"total": sum(len(v) for v in cats.values()), "categories": cats}

        def _files(self, rel: str) -> dict:
            p = self._safe_path(rel)
            ws = self._workspace().resolve()
            items = []
            for it in sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
                if it.name in (".codeforge", "__pycache__", ".git", ".venv", "node_modules"):
                    continue
                items.append({"name": it.name, "dir": it.is_dir(), "size": it.stat().st_size if it.is_file() else None,
                              "path": it.relative_to(ws).as_posix()})
            return {"path": p.relative_to(ws).as_posix() if p != ws else "", "items": items}

    return H


def serve(config: str | None = None, host: str = "127.0.0.1", port: int = 7860, token: str | None = None,
          runner: Runner | None = None, block: bool = True):
    cfg_path = Path(config) if config else Path("config.yaml").resolve()
    runner = runner or Runner(cfg_path)
    httpd = ThreadingHTTPServer((host, port), make_handler(runner, token))
    httpd.daemon_threads = True
    url = f"http://{host if host != '0.0.0.0' else '127.0.0.1'}:{port}" + (f"/?token={token}" if token else "")
    if not block:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return httpd, runner
    print(f"CodeForge WebUI en {url}  (Ctrl+C para salir)")
    if host == "0.0.0.0" and not token:
        print("⚠  Escuchando en toda la red SIN token: cualquiera en tu red podría controlar el agente.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runner.stop()
        httpd.server_close()
