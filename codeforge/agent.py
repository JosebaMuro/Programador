"""Agente programador autónomo: grafo de razonamiento + herramientas + memoria + visión.

Grafo de ejecución::

    recall ──► plan ──► act ──► execute ──┬──► act            (seguir)
                ▲                         ├──► plan           (replanificar tras fallos)
                │                         ├──► verify ──┬──► reflect ──► END
                └─────────────────────────┘             └──► act (faltan cosas)
                                          └──► reflect     (límite de pasos)

* recall : recupera lecciones, procedimientos (skills), hechos y estado del workspace
* plan   : descompone el objetivo en pasos y criterios de éxito verificables
* act    : el LLM elige la siguiente acción (JSON restringido por gramática)
* execute: ejecuta la herramienta, registra estadísticas y observaciones (texto + imágenes)
* verify : lint + tests + autoevaluación contra los criterios de éxito
* reflect: extrae lecciones y skills reutilizables -> aprendizaje continuo
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from codeforge.config import Config
from codeforge.graph import END, StateGraph, load_checkpoint
from codeforge.llm import BaseLLM, ContextOverflowError, user_message
from codeforge.memory import Memory
from codeforge.safety import Policy
from codeforge.sandbox import Sandbox
from codeforge.tools.base import ToolRegistry, ToolResult

SYSTEM_PROMPT = """Eres CodeForge, un ingeniero de software autónomo que trabaja 100 % en local.
Resuelves tareas de programación de principio a fin: investigas, diseñas, escribes código,
lo ejecutas, lo pruebas, depuras y entregas un resultado que funciona.

Entorno:
- Workspace: {workspace} (tu directorio de trabajo; rutas relativas a él)
- Sandbox: {sandbox} (contenedor PyBox: solo ve el workspace, sin red salvo network=true; su propio
  Python está en .venv del workspace — instala dependencias con install_package)
- Política de anfitrión: {safety}
- Sistema: {system}

Forma de trabajar (como un buen ingeniero):
  explora (repo_map, list_dir, search_code, read_file) → reproduce el problema o escribe un test →
  edita → ejecuta → prueba → corrige hasta que funcione → finish.

Reglas:
1. Responde SIEMPRE con un único objeto JSON: {{"thought": "...", "action": "<herramienta>", "args": {{...}}}}.
2. Una acción por paso. Lee antes de editar. Para cambios pequeños usa edit_file (old = fragmento copiado del
   fichero) o edit_lines (por números de línea de read_file); write_file para ficheros nuevos.
3. Tras escribir código, ejecútalo o pruébalo. Si falla, lee el error y corrige; no repitas la misma acción fallida.
4. Usa repo_map y code_graph para entender proyectos grandes antes de modificarlos.
5. Tienes una biblioteca de 100 herramientas de IA (texto, RAG, datos, matemáticas, ML, LLM, código, documentos);
   solo ves las más relevantes. Si necesitas otra, búscala con find_tools y úsala en el paso siguiente.
   Si necesitas una capacidad que no existe y la usarás más de una vez, créala con create_tool (con tests).
   Si una herramienta propia falla o se queda corta, mejórala con update_tool.
6. Las acciones sobre el sistema anfitrión (target=host, ratón, teclado, apps) solo cuando la tarea lo requiera.
7. Para ver la pantalla o una web usa screenshot/browser: recibirás la imagen en el siguiente paso.
8. NO uses finish hasta haber hecho el trabajo y haberlo comprobado ejecutándolo: CodeForge comprueba de verdad
   que los ficheros existen, que no hay errores de sintaxis y que los tests pasan, y rechaza el finish si no.
   Cuando todo esté hecho y verificado: {{"action": "finish", "args": {{"answer": "resumen de lo hecho, ficheros y cómo usarlo"}}}}.
9. Responde en {language}.

Herramientas disponibles:
{tools}
- finish(answer: string) — termina la tarea
{knowledge}"""

# Los límites de longitud se convierten en la gramática de llama.cpp: el modelo no puede divagar
# sin cerrar el JSON, lo que evita respuestas truncadas con modelos pequeños.
_S = lambda n: {"type": "string", "maxLength": n}  # noqa: E731
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": _S(1500),
        "steps": {"type": "array", "items": _S(300), "minItems": 1, "maxItems": 12},
        "success_criteria": {"type": "array", "items": _S(300), "minItems": 1, "maxItems": 8},
    },
    "required": ["analysis", "steps", "success_criteria"],
}
VERIFY_SCHEMA = {
    "type": "object",
    "properties": {"complete": {"type": "boolean"}, "missing": _S(1000)},
    "required": ["complete", "missing"],
}
REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": _S(800),
        "lessons": {"type": "array", "items": _S(400), "maxItems": 5},
        "skill": {"type": ["object", "null"], "properties": {
            "name": _S(80), "description": _S(300),
            "steps": {"type": "array", "items": _S(200), "maxItems": 12}}},
    },
    "required": ["summary", "lessons"],
}


_JSON_TYPES = {"string", "integer", "number", "boolean", "array", "object"}


def act_schema(specs) -> dict:
    """Esquema de la decisión del agente: una alternativa por herramienta, con sus argumentos
    obligatorios y sus tipos. llama.cpp lo convierte en gramática, así que el modelo no puede elegir
    una herramienta inexistente ni olvidar un argumento obligatorio."""
    if specs and isinstance(next(iter(specs)), str):  # compatibilidad: lista de nombres
        names = sorted(specs)
        return {"type": "object", "required": ["thought", "action", "args"],
                "properties": {"thought": {"type": "string", "maxLength": 1500},
                               "action": {"type": "string", "enum": names + ["finish"]}, "args": {"type": "object"}}}
    options = []
    for spec in sorted(specs, key=lambda x: x.name):
        props = {}
        for k, v in spec.params.items():
            t = v.get("type")
            if isinstance(t, list):
                t = [x for x in t if x in _JSON_TYPES] or "string"
            elif t not in _JSON_TYPES:
                t = "string"
            p: dict = {"type": t}
            if v.get("enum"):
                p = {"type": "string", "enum": list(v["enum"])}
            props[k] = p
        options.append({"type": "object", "required": ["thought", "action", "args"], "properties": {
            "thought": {"type": "string", "maxLength": 1500}, "action": {"const": spec.name},
            "args": {"type": "object", "properties": props, "required": list(spec.required),
                     "additionalProperties": False}}})
    options.append({"type": "object", "required": ["thought", "action", "args"], "properties": {
        "thought": {"type": "string", "maxLength": 1500}, "action": {"const": "finish"},
        "args": {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"],
                 "additionalProperties": False}}})
    return {"anyOf": options}


# ======================================================================== contexto
class Context:
    """Todo lo que una herramienta puede usar."""

    def __init__(self, cfg: Config, llm: BaseLLM, ask: Callable[[str], str] | None = None,
                 confirm: Callable[[str], bool] | None = None):
        self.cfg = cfg
        self.llm = llm
        self.workspace = cfg.resolve(cfg.get_path("workspace.root"))
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / ".codeforge").mkdir(exist_ok=True)
        self.policy = Policy(cfg["safety"], self.workspace, confirm)
        self.sandbox = Sandbox(cfg["sandbox"], self.workspace, cfg.resolve(cfg.get_path("sandbox.state_dir")))
        self.memory = Memory(cfg.resolve(cfg.get_path("memory.db")), llm.embed)
        self.registry = ToolRegistry(cfg.resolve(cfg.get_path("tools.user_dir")),
                                     cfg.get_path("tools.auto_reload", True)).load_all()
        self.ask = ask
        self.extras: dict[str, Any] = {}
        self.cleanup: list[Callable] = []
        self.touched_files: set[str] = set()
        self._backups = self.workspace / ".codeforge" / "backups"

    @property
    def graph(self):
        """Grafo de conocimiento persistente (comparte memory.db)."""
        g = self.extras.get("kgraph")
        if g is None:
            from codeforge.kgraph import KnowledgeGraph

            g = self.extras["kgraph"] = KnowledgeGraph(self.cfg.resolve(self.cfg.get_path("memory.db")), self.llm.embed)
            self.cleanup.append(g.close)
        return g

    @property
    def memmanager(self):
        """Gestor de conversaciones y del límite de tokens."""
        mm = self.extras.get("memmanager")
        if mm is None:
            from codeforge.memmanager import MemoryManager

            c = self.cfg
            mm = self.extras["memmanager"] = MemoryManager(
                c.resolve(c.get_path("memory.db")), self.llm,
                {"n_ctx": c.get_path("llm.n_ctx"), "reply_tokens": c.get_path("llm.max_tokens"),
                 "context_tokens": c.get_path("memory.context_tokens", 0)})
            self.cleanup.append(mm.close)
        return mm

    def backup(self, p: Path) -> None:
        if not p.is_file():
            return
        key = hashlib.md5(str(p).encode()).hexdigest()[:16]
        d = self._backups / key
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, d / f"{int(time.time() * 1000)}_{p.name}")
        (d / "_path.txt").write_text(str(p), encoding="utf-8")

    def restore(self, p: Path) -> str:
        d = self._backups / hashlib.md5(str(p).encode()).hexdigest()[:16]
        copies = sorted(x for x in d.glob("*") if x.name != "_path.txt") if d.exists() else []
        if not copies:
            return f"No hay copias de {p}"
        shutil.copy2(copies[-1], p)
        copies[-1].unlink()
        return f"Restaurado {p} desde {copies[-1].name}"

    def close(self) -> None:
        for fn in self.cleanup:
            try:
                fn()
            except Exception:
                pass
        self.memory.close()


# ======================================================================== agente
class Agent:
    def __init__(self, ctx: Context, on_event: Callable[[str, dict], None] | None = None):
        self.ctx = ctx
        self.cfg = ctx.cfg
        self.on_event = on_event or (lambda kind, data: None)
        self.graph = self._build_graph()

    # ------------------------------------------------------------ grafo
    def _build_graph(self) -> StateGraph:
        g = StateGraph()
        g.add_node("recall", self.node_recall)
        g.add_node("plan", self.node_plan)
        g.add_node("act", self.node_act)
        g.add_node("execute", self.node_execute)
        g.add_node("verify", self.node_verify)
        g.add_node("reflect", self.node_reflect)
        g.set_entry("recall")
        g.add_edge("recall", "plan")
        g.add_edge("plan", "act")
        g.add_edge("act", "execute")
        g.add_conditional_edges("execute", self.route_after_execute)
        g.add_conditional_edges("verify", lambda s: "reflect" if s.get("verified") or s["verify_attempts"] > 2
                                or s["step"] >= self.cfg.get_path("agent.max_steps") else "act")
        g.add_edge("reflect", END)
        return g

    def route_after_execute(self, s: dict) -> str:
        if self.ctx.extras.get("stop"):
            s["status"] = "stopped"
            return "reflect"
        if s.get("finish_requested"):
            return "verify"
        if s["step"] >= self.cfg.get_path("agent.max_steps"):
            s["status"] = "max_steps"
            return "reflect"
        if s["failures_in_row"] >= self.cfg.get_path("agent.replan_after_failures"):
            return "plan"
        return "act"

    # ------------------------------------------------------------ nodos
    def node_recall(self, s: dict) -> dict:
        mem = self.ctx.memory
        lessons = mem.search_lessons(s["goal"], self.cfg.get_path("memory.top_k", 6))
        skills = mem.search_skills(s["goal"], 3)
        from codeforge.tools.builtin.fs import list_dir

        tree = list_dir(self.ctx, ".", 2)
        from codeforge import verify

        self.ctx.extras["snapshot"] = verify.snapshot(self.ctx.workspace)
        try:  # mapa del repositorio (estilo aider): qué hay y dónde, sin leer todos los ficheros
            from codeforge.codegraph import CodeGraph

            rmap = CodeGraph(self.ctx.workspace).build().repo_map(2500)
            if rmap:
                tree = tree[:1500] + "\n\nMapa del código (ficheros más usados primero):\n" + rmap
        except Exception:  # noqa: BLE001 - el mapa es una ayuda
            pass
        self.on_event("recall", {"lessons": len(lessons), "skills": len(skills)})
        try:
            graph = self.ctx.graph.context_for(s["goal"], int(self.cfg.get_path("memory.graph_nodes", 6)), 2000)
        except Exception:  # noqa: BLE001 - el grafo es una ayuda, nunca bloquea la tarea
            graph = ""
        return {"lessons": lessons, "skills": skills, "facts": mem.get_facts(), "graph": graph,
                "workspace_tree": tree[:4500], "recent": mem.recent_episodes(3)}

    def node_plan(self, s: dict) -> dict:
        replanning = bool(s.get("plan"))
        ctx_txt = self._knowledge_block(s)
        prompt = f"Objetivo: {s['goal']}\n\nEstado del workspace:\n{s['workspace_tree']}\n{ctx_txt}\n"
        if replanning:
            prompt += ("\nEl plan anterior está fallando. Historial reciente:\n" + self._history_text(s, 6) +
                       "\nAnaliza la causa raíz y propone un plan NUEVO y distinto.")
        prompt += "\nDevuelve JSON {analysis, steps, success_criteria} con pasos concretos y criterios verificables."
        try:
            data = self.ctx.llm.chat_json(
                [{"role": "system", "content": "Eres un arquitecto de software meticuloso. Responde solo JSON."},
                 user_message(prompt, s.get("images", []) if not replanning else [])], schema=PLAN_SCHEMA)
        except Exception as e:  # noqa: BLE001 - el agente sigue con un plan mínimo
            data = {"analysis": f"(no se pudo generar el plan: {e})", "steps": [s["goal"]],
                    "success_criteria": ["El objetivo está cumplido y comprobado"]}
        self.on_event("plan", data)
        return {"plan": data.get("steps", []), "criteria": data.get("success_criteria", []),
                "analysis": data.get("analysis", ""), "failures_in_row": 0,
                "replans": s.get("replans", 0) + int(replanning)}

    def _ctx_chars(self, images: int = 0) -> int:
        """Caracteres que caben en el prompt: (n_ctx − respuesta − margen) × ~3 caracteres/token."""
        n_ctx = int(self.cfg.get_path("llm.n_ctx", 16384) or 16384)
        out = int(self.cfg.get_path("llm.max_tokens", 2048) or 2048)
        return max(1500, (n_ctx - out - 300 - 1100 * images) * 3)

    def _act_messages(self, s: dict, images: list, level: int) -> tuple[str, str]:
        """Construye el prompt del paso; cada nivel es más compacto (historial, resultados, catálogo)."""
        reg = self.ctx.registry
        full_last, obs = [(8, 6000), (4, 2500), (2, 1200), (1, 500)][level]
        specs = self._tool_specs(s, level)
        catalog = reg.catalog(self.ctx.memory.tool_stats(), specs) if level < 2 else reg.catalog_compact(specs)
        system = SYSTEM_PROMPT.format(
            workspace=self.ctx.workspace, sandbox=self.ctx.sandbox.kind, safety=self.ctx.policy.mode,
            system=s.get("system", ""), language=self.cfg.get_path("agent.language", "es"),
            tools=catalog, knowledge=self._knowledge_block(s) if level < 3 else "")
        head = (f"OBJETIVO: {s['goal']}\n\nPLAN:\n" + "\n".join(f"{i + 1}. {p}" for i, p in enumerate(s["plan"])) +
                "\n\nCRITERIOS DE ÉXITO:\n" + "\n".join(f"- {c}" for c in s["criteria"]) +
                f"\n\nHISTORIAL (paso {s['step']}/{self.cfg.get_path('agent.max_steps')}):\n")
        tail = (f"\n\nATENCIÓN: {s['feedback'][:1500]}" if s.get("feedback") else "") + "\n\nDecide la siguiente acción."
        room = self._ctx_chars(len(images)) - len(system) - len(head) - len(tail)
        history = self._history_text(s, full_last, max_chars=max(room, 400), obs_limit=obs) or "(aún no hay acciones)"
        return system, head + history + tail

    def node_act(self, s: dict) -> dict:
        reg = self.ctx.registry
        reg.refresh()
        images = s.get("pending_images", []) if self.ctx.llm.supports_vision else []
        if s["step"] == 0:
            images = list(s.get("images", [])) + images
        budget = self._ctx_chars(len(images))
        level = 0
        system, body = self._act_messages(s, images, level)
        while len(system) + len(body) > budget and level < 3:
            level += 1
            system, body = self._act_messages(s, images, level)
        decision = None
        while decision is None:
            try:
                decision = self.ctx.llm.chat_json([{"role": "system", "content": system}, user_message(body, images)],
                                                  schema=act_schema(self._tool_specs(s, level)))
            except ContextOverflowError as e:
                if level >= 3 and not images:
                    decision = {"thought": "(el contexto del modelo es demasiado pequeño)", "action": "__invalid__",
                                "args": {"error": f"{e}. Aumenta llm.n_ctx en config.yaml"}}
                    break
                if level >= 3:
                    images = []  # último recurso: sin imágenes
                prev = len(system) + len(body)
                while True:  # sube de nivel hasta que el prompt sea realmente más corto
                    level = min(level + 1, 3)
                    system, body = self._act_messages(s, images, level)
                    if len(system) + len(body) < prev or level == 3:
                        break
            except Exception as e:  # noqa: BLE001 - cuenta como paso fallido; tras varios, se replanifica
                decision = {"thought": "(el modelo no produjo una acción válida)", "action": "__invalid__",
                            "args": {"error": str(e)[:300]}}
        if not isinstance(decision.get("args"), dict):
            decision["args"] = {}
        if not isinstance(decision.get("action"), str) or not decision["action"]:
            decision = {"thought": "(respuesta sin acción válida)", "action": "__invalid__",
                        "args": {"raw": json.dumps(decision, ensure_ascii=False)[:300]}}
        self.on_event("act", decision)
        return {"decision": decision, "pending_images": [], "feedback": ""}

    def node_execute(self, s: dict) -> dict:
        d = s["decision"]
        action, args = d.get("action", ""), d.get("args") or {}
        step = s["step"] + 1
        if action == "finish":
            entry = {"step": step, "thought": d.get("thought", ""), "action": "finish", "args": args, "ok": True,
                     "result": "Solicitud de finalización"}
            return {"history": s["history"] + [entry], "step": step, "finish_requested": True,
                    "answer": args.get("answer", "")}
        # detección de bucles: misma acción y argumentos que falló justo antes
        last = s["history"][-1] if s["history"] else None
        if action == "__invalid__":
            res = ToolResult(False, error="El modelo no produjo una acción válida: " + str(args.get("error", ""))
                             + ". Responde con un único objeto JSON {thought, action, args}.")
        elif last and not last["ok"] and last["action"] == action and last["args"] == args:
            res = ToolResult(False, error="Acción idéntica a la anterior que ya falló. Cambia de enfoque.")
        else:
            res = self.ctx.registry.call(action, self.ctx, args)
        self.ctx.memory.record_tool(action, res.ok, res.duration, res.error)
        limit = self.cfg.get_path("agent.observation_max_chars", 6000)
        entry = {"step": step, "thought": d.get("thought", ""), "action": action, "args": args,
                 "ok": res.ok, "result": res.as_text(limit), "images": res.images}
        self.on_event("observe", entry)
        history = s["history"] + [entry]
        from codeforge.stuck import detect

        stuck = detect(history)
        fails = 0 if res.ok else s["failures_in_row"] + 1
        if stuck:
            self.on_event("stuck", {"message": stuck})
            fails = max(fails, int(self.cfg.get_path("agent.replan_after_failures", 3)))  # replanifica ya
        return {"history": history, "step": step, "failures_in_row": fails,
                "pending_images": res.images[-2:], "finish_requested": False, "feedback": stuck or ""}

    def node_verify(self, s: dict) -> dict:
        from codeforge import verify

        before = self.ctx.extras.get("snapshot")
        if before is None:  # tarea reanudada: no se sabe qué había antes
            before = {}
        chk = verify.check(self.ctx, s["goal"], s.get("history", []), before,
                           run_tests=bool(self.cfg.get_path("agent.verify_with_tests", True)))
        problems = chk["problems"]
        verdict = {"complete": True, "missing": ""}
        if not problems:
            prompt = (f"Objetivo: {s['goal']}\nCriterios:\n" + "\n".join(f"- {c}" for c in s["criteria"]) +
                      "\n\nComprobaciones automáticas superadas: " + ("; ".join(chk["evidence"]) or "ninguna") +
                      f"\n\nHistorial:\n{self._history_text(s, 12)}\n\nRespuesta final propuesta:\n{s.get('answer', '')}"
                      "\n\n¿Se cumplen TODOS los criterios con evidencia en el historial? JSON {complete, missing}.")
            try:
                verdict = self.ctx.llm.chat_json(
                    [{"role": "system", "content": "Eres un revisor de código exigente pero justo. Solo JSON."},
                     {"role": "user", "content": prompt}], schema=VERIFY_SCHEMA)
            except Exception as e:  # noqa: BLE001
                verdict = {"complete": False, "missing": f"no se pudo verificar ({e})"}
        ok = not problems and bool(verdict.get("complete"))
        feedback = "" if ok else ("La verificación falló (el trabajo NO está terminado): " +
                                  ("\n".join(problems) or verdict.get("missing", "")))
        self.on_event("verify", {"ok": ok, "feedback": feedback, "evidence": chk["evidence"]})
        return {"verified": ok, "feedback": feedback, "verify_attempts": s["verify_attempts"] + 1,
                "evidence": chk["evidence"], "status": "done" if ok else s.get("status", "running")}

    def node_reflect(self, s: dict) -> dict:
        success = bool(s.get("verified"))
        prompt = (f"Objetivo: {s['goal']}\nResultado: {'ÉXITO' if success else 'NO COMPLETADO'}\n"
                  f"Historial:\n{self._history_text(s, 30)}\n\n"
                  "Reflexiona como un ingeniero senior. Devuelve JSON con: summary (resumen breve), "
                  "lessons (2-5 lecciones GENERALIZABLES y accionables para futuras tareas: errores evitables, "
                  "comandos que funcionaron, trampas del entorno), skill (si la tarea fue exitosa y reutilizable: "
                  "{name, description, steps}; si no, null).")
        try:
            data = self.ctx.llm.chat_json(
                [{"role": "system", "content": "Extraes conocimiento reutilizable. Solo JSON."},
                 {"role": "user", "content": prompt}], schema=REFLECT_SCHEMA)
        except Exception as e:
            data = {"summary": f"(reflexión fallida: {e})", "lessons": [], "skill": None}
        mem = self.ctx.memory
        # Higiene del aprendizaje: lecciones con contenido y procedimientos solo de tareas comprobadas de
        # verdad (ficheros/tests), para que un modelo pequeño no llene la memoria de basura.
        goal_l = s["goal"].strip().lower()
        data["lessons"] = [l for l in data.get("lessons", []) if isinstance(l, str) and len(l.split()) >= 5
                           and l.strip().lower() != goal_l][:5]
        if not any(h.get("ok") and h.get("action") not in ("finish", "__invalid__") for h in s.get("history", [])):
            data["lessons"] = []  # sin ninguna acción con éxito no hay nada fiable que aprender
        for lesson in data["lessons"]:
            mem.add_lesson(lesson, ["reflexión", "éxito" if success else "fallo"])
        mem.reinforce_lessons([l["id"] for l in s.get("lessons", [])], success)
        skill = data.get("skill")
        proven = success and s["step"] > 1 and any(e.startswith(("tests", "existe")) for e in s.get("evidence", []))
        if not (isinstance(skill, dict) and len(skill.get("steps") or []) >= 2):
            skill = None
        data["skill"] = skill if proven else None
        if proven and skill and skill.get("name"):
            mem.save_skill(skill["name"], skill.get("description", ""), skill.get("steps", []))
        try:
            g = self.ctx.graph
            task = g.add_node(s["goal"][:120], "tarea", data.get("summary", ""), "agente")
            for lesson in data.get("lessons", [])[:5]:
                g.add_edge(task, g.add_node(lesson[:80], "lección", lesson, "agente"), "enseñó")
            if proven and skill and skill.get("name"):
                g.add_edge(task, g.add_node(skill["name"], "herramienta", skill.get("description", ""), "agente"), "creó")
        except Exception:  # noqa: BLE001
            pass
        if success and self.cfg.get_path("agent.auto_commit", True):
            self._auto_commit(s["goal"])
        mem.add_episode(s["goal"], "done" if success else s.get("status", "failed"), data.get("summary", ""),
                        s["step"], {"answer": s.get("answer", ""), "files": sorted(self.ctx.touched_files)})
        self.on_event("reflect", data)
        return {"status": "done" if success else (s.get("status") if s.get("status") != "running" else "failed"),
                "summary": data.get("summary", "")}

    # ------------------------------------------------------------ utilidades
    def _auto_commit(self, goal: str) -> None:
        """Como aider: si el workspace es un repositorio git, cada tarea terminada queda en un commit
        propio (se deshace con ``git revert``/``git reset``). Nunca hace push."""
        ws = self.ctx.workspace
        if not (ws / ".git").exists() or not shutil.which("git"):
            return
        import subprocess

        try:
            excl = ws / ".git" / "info" / "exclude"
            excl.parent.mkdir(parents=True, exist_ok=True)
            cur = excl.read_text(encoding="utf-8") if excl.exists() else ""
            add = [x for x in (".codeforge/", ".venv/", "__pycache__/") if x not in cur.split()]
            if add:
                excl.write_text(cur.rstrip("\n") + ("\n" if cur else "") + "\n".join(add) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=ws, capture_output=True, timeout=60)
            r = subprocess.run(["git", "-c", "user.name=CodeForge", "-c", "user.email=codeforge@localhost", "commit",
                                "-q", "-m", f"codeforge: {goal[:68]}"], cwd=ws, capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                self.on_event("commit", {"message": goal[:68]})
        except Exception:  # noqa: BLE001
            pass

    def _tool_specs(self, s: dict, level: int = 0) -> list:
        """Herramientas básicas + las de IA relevantes para el objetivo, el plan y lo último ocurrido.
        Con poco contexto (``level`` alto) se envían menos, también de las básicas."""
        from codeforge.toolselect import select_tools

        hist = s.get("history", [])[-3:]
        query = " ".join([s.get("goal", ""), " ".join(s.get("plan", [])), s.get("feedback", "")] +
                         [h.get("thought", "") for h in hist])
        mentioned = " ".join(h.get("result", "")[:4000] + " " + h.get("action", "") for h in hist)
        k = int(self.cfg.get_path("tools.ia_top_k", 10))
        k, core_k = [(k, None), (k, None), (max(1, k // 2), 12), (max(1, k // 4), 6)][min(level, 3)]
        return select_tools(self.ctx.registry, query, k, mentioned, core_k=core_k, offline=bool(self.cfg.get_path("offline", False)),
                            enabled=bool(self.cfg.get_path("tools.select", True)))

    def _knowledge_block(self, s: dict) -> str:
        parts = []
        if s.get("graph"):
            parts.append("Memoria en grafo (lo que sabes de antes):\n" + s["graph"])
        if s.get("lessons"):
            parts.append("Lecciones aprendidas en tareas anteriores:\n" +
                         "\n".join(f"- {l['text']}" for l in s["lessons"]))
        if s.get("skills"):
            parts.append("Procedimientos que ya te funcionaron:\n" + "\n".join(
                f"- {k['name']}: {k['description']} | pasos: {' → '.join(k['steps'][:8])}" for k in s["skills"]))
        if s.get("facts"):
            parts.append("Hechos conocidos:\n" + "\n".join(f"- {k}: {v}" for k, v in list(s["facts"].items())[:20]))
        return ("\n\n" + "\n\n".join(parts)) if parts else ""

    def _history_text(self, s: dict, full_last: int = 8, max_chars: int | None = None,
                      obs_limit: int | None = None) -> str:
        """Historial: los últimos ``full_last`` pasos completos y una línea por cada anterior.
        Con ``max_chars`` se omiten los pasos más antiguos hasta que quepa."""
        hist = s.get("history", [])
        max_chars = max_chars or self._ctx_chars() // 2
        parts: list[str] = []
        used = 0
        for i, h in enumerate(reversed(hist)):
            if i < full_last:
                res = h["result"]
                if obs_limit and len(res) > obs_limit:
                    res = res[: obs_limit // 2] + "\n…\n" + res[-obs_limit // 2:]
                mark = "OK" if h["ok"] else "FALLO"
                txt = (f"[{h['step']}] pensamiento: {h['thought'][:800]}\n    acción: {h['action']} "
                       f"{_short(h['args'], 600)}\n    resultado ({mark}):\n{_indent(res)}")
            else:
                txt = f"[{h['step']}] {'✓' if h['ok'] else '✗'} {h['action']}({_short(h['args'])})"
            if used + len(txt) > max_chars and parts:
                parts.append(f"… ({len(hist) - i} pasos anteriores omitidos)")
                break
            parts.append(txt[: max(200, max_chars - used)])
            used += len(txt) + 1
        return "\n".join(reversed(parts))

    # ------------------------------------------------------------ API pública
    def run(self, goal: str, images: list[str] | None = None, resume: Path | None = None) -> dict:
        import platform

        ckpt = self.ctx.workspace / ".codeforge" / "checkpoints" / f"task_{int(time.time())}.json"
        if resume:
            state = load_checkpoint(resume)
            ckpt = resume
        else:
            state = {"goal": goal, "images": images or [], "history": [], "step": 0, "failures_in_row": 0,
                     "verify_attempts": 0, "plan": [], "criteria": [], "status": "running",
                     "system": f"{platform.system()} {platform.release()} ({platform.machine()})"}
        try:
            state = self.graph.run(state, checkpoint=ckpt)
        finally:
            self.ctx.registry.refresh()
        state["checkpoint"] = str(ckpt)
        return state


def _short(args: Any, n: int = 160) -> str:
    t = json.dumps(args, ensure_ascii=False)
    return t if len(t) <= n else t[:n] + "…"


def _indent(t: str, pad: str = "      ") -> str:
    return "\n".join(pad + l for l in t.splitlines())
