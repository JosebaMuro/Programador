"""Modo chat: conversar, preguntar, enseñar y aprender.

Cada mensaje:
  1. Comandos (/aprende, /olvida, /memoria, /resumen, /ayuda).
  2. Si es enorme (un documento pegado), se trocea: los fragmentos se guardan en el grafo como
     nodos ``fragmento`` unidos a un nodo ``documento`` con su resumen, y en la conversación solo
     queda el resumen. Así nunca se supera el límite de tokens y el contenido sigue disponible.
  3. Se recupera del grafo lo relevante y el gestor de memoria arma el contexto que cabe
     (resumiendo los turnos antiguos si hace falta).
  4. El modelo responde o llama a herramientas (máx. ``chat.max_tool_calls``), con JSON
     restringido por gramática a las herramientas seleccionadas.
  5. Aprendizaje: de las afirmaciones del usuario se extraen tripletas sujeto–relación–objeto
     que se guardan en el grafo.
"""
from __future__ import annotations

import re
import time
from typing import Callable

from codeforge.memmanager import chunk_text, estimate_tokens

TRIPLES_SCHEMA = {
    "type": "object", "required": ["triples"],
    "properties": {"triples": {"type": "array", "maxItems": 12, "items": {
        "type": "object", "required": ["sujeto", "relacion", "objeto"],
        "properties": {
            "sujeto": {"type": "string", "maxLength": 80},
            "relacion": {"type": "string", "maxLength": 40},
            "objeto": {"type": "string", "maxLength": 120},
            "tipo_sujeto": {"type": "string", "enum": ["concepto", "hecho", "persona", "proyecto", "herramienta",
                                                       "preferencia", "documento", "tarea"]},
            "tipo_objeto": {"type": "string", "enum": ["concepto", "hecho", "persona", "proyecto", "herramienta",
                                                       "preferencia", "documento", "tarea"]},
            "detalle": {"type": "string", "maxLength": 300}}}}},
}

CHAT_SYSTEM = """Eres CodeForge, un asistente de IA que funciona 100 % en local en este dispositivo.
Conversas, respondes preguntas, explicas, enseñas y aprendes de lo que te cuenta el usuario.

- Lo que sabes de conversaciones anteriores está en «Memoria relevante». Úsalo; si el usuario
  dice algo distinto, cree al usuario.
- Si hace falta calcular, analizar datos, leer o escribir ficheros, buscar en la web o en documentos,
  o una técnica de IA concreta, usa UNA herramienta por paso. Si no hace falta, responde directamente.
- Tienes 100 herramientas de IA pero solo ves las más relevantes: usa find_tools si buscas otra.
- Responde SIEMPRE con un objeto JSON {{"thought": "breve", "action": "...", "args": {{...}}}}.
  Para contestar al usuario: {{"action": "responder", "args": {{"texto": "tu respuesta en Markdown"}}}}.
- Idioma: {language}. Sé claro y directo.

Herramientas:
{tools}
- responder(texto: string) — contesta al usuario"""

HELP = """**Comandos del chat**
- `/aprende <texto>` — guarda ese conocimiento en el grafo de memoria
- `/olvida <concepto>` — borra un nodo del grafo
- `/memoria <consulta>` — muestra qué recuerdo sobre algo
- `/resumen` — resumen y uso de tokens de esta conversación
- `/modelos [tipo]` — modelos instalados y activos (llm, image, lora, controlnet, embedding…)
- `/ayuda` — esta ayuda

Puedes pegar textos muy largos: se trocean y se guardan en la memoria para consultarlos después."""


def extract_triples(llm, text: str, max_chars: int = 6000) -> list[dict]:
    """Conocimiento estructurado de un texto: [{sujeto, relacion, objeto, tipo_*, detalle}]."""
    prompt = ("Extrae el conocimiento DURADERO del texto como tripletas (sujeto, relación, objeto): hechos, "
              "preferencias del usuario, definiciones, relaciones entre conceptos o proyectos. Relación en "
              "minúsculas_con_guiones (p. ej. es_un, usa, prefiere, trabaja_en, parte_de). Ignora saludos, "
              "preguntas, peticiones u órdenes al asistente y opiniones pasajeras. Si no hay nada que aprender, devuelve una lista vacía.\n\n"
              f"Texto:\n{text[:max_chars]}\n\nJSON {{triples: [...]}}")
    try:
        r = llm.chat_json([{"role": "user", "content": prompt}], schema=TRIPLES_SCHEMA)
    except Exception:  # noqa: BLE001 - aprender es opcional
        return []
    out = []
    for t in r.get("triples", []) if isinstance(r, dict) else []:
        if isinstance(t, dict) and str(t.get("sujeto", "")).strip():
            out.append(t)
    return out


def chat_schema(specs) -> dict:
    from codeforge.agent import act_schema

    sch = act_schema(specs)
    for opt in sch["anyOf"]:
        opt["properties"]["thought"] = {"type": "string", "maxLength": 300}
        if opt["properties"]["action"] == {"const": "finish"}:
            opt["properties"]["action"] = {"const": "responder"}
            opt["properties"]["args"] = {"type": "object", "required": ["texto"], "additionalProperties": False,
                                         "properties": {"texto": {"type": "string"}}}
    return sch


def _looks_informative(text: str) -> bool:
    t = text.strip()
    return len(t.split()) >= 6 and not t.endswith("?") and not t.startswith("¿")


class ChatSession:
    def __init__(self, ctx, on_event: Callable[[str, dict], None] | None = None):
        self.ctx = ctx
        self.cfg = ctx.cfg
        self.mm = ctx.memmanager
        self.graph = ctx.graph
        self.on_event = on_event or (lambda kind, data: None)

    # ------------------------------------------------------------ conversación
    def send(self, conv: int | None, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise ValueError("mensaje vacío")
        if not conv:
            conv = self.mm.new_conversation(re.sub(r"\s+", " ", text)[:60])
        self.mm.info(conv)  # valida que existe
        t0 = time.time()
        if text.startswith("/"):
            reply = self._command(conv, text)
            if reply is not None:
                self.mm.add(conv, "user", text, {"command": True})
                self.mm.add(conv, "assistant", reply, {"command": True})
                return {"conv": conv, "reply": reply, "tools": [], "learned": None, "report": self.mm.info(conv)}
        stored, doc = self._maybe_ingest(text)
        self.mm.add(conv, "user", stored, {"document": doc} if doc else {})
        reply, tools, report = self._respond(conv, text if not doc else stored)
        learned = None
        mode = self.cfg.get_path("chat.auto_learn", "smart")
        if not doc and (mode == "always" or (mode == "smart" and _looks_informative(text))):
            learned = self.learn(text, f"chat:{conv}")
        secs = round(time.time() - t0, 1)
        self.mm.add(conv, "assistant", reply, {"tools": tools, "tokens": report, "learned": learned, "seconds": secs})
        res = {"conv": conv, "reply": reply, "tools": tools, "learned": learned, "document": doc,
               "report": report, "seconds": secs}
        self.on_event("chat_done", {"conv": conv})
        return res

    def _respond(self, conv: int, query: str) -> tuple[str, list, dict]:
        from codeforge.toolselect import select_tools

        reg = self.ctx.registry
        reg.refresh()
        knowledge = self.graph.context_for(query[-1500:], int(self.cfg.get_path("memory.graph_nodes", 6)), 2500)
        lessons = self.ctx.memory.search_lessons(query[-1000:], 3)
        if lessons:
            knowledge += "\nLecciones:\n" + "\n".join(f"- {l['text']}" for l in lessons)
        use_tools = bool(self.cfg.get_path("chat.tools", True))
        k = int(self.cfg.get_path("tools.ia_top_k", 10))
        core_k = 8
        specs: list = []
        while use_tools:  # tantas herramientas como quepan en ~1/3 del contexto
            specs = select_tools(reg, query[-1500:], k, core_k=core_k, offline=bool(self.cfg.get_path("offline", False)),
                                 enabled=bool(self.cfg.get_path("tools.select", True)))
            # en el chat se pregunta respondiendo; las de anfitrión solo si la política lo permite
            specs = [s for s in specs if s.name != "ask_user" and (s.scope != "host" or self.ctx.policy.mode != "safe")]
            if estimate_tokens(CHAT_SYSTEM + reg.catalog_compact(specs)) <= self.mm.budget() * 0.33 or k + core_k == 0:
                break
            k, core_k = k // 2, core_k // 2
        mentioned = ""
        tools_log: list[dict] = []
        extra = ""
        temp = float(self.cfg.get_path("chat.temperature", 0.4))
        for step in range(int(self.cfg.get_path("chat.max_tool_calls", 4)) + 1):
            last = step == int(self.cfg.get_path("chat.max_tool_calls", 4)) or not specs
            system = CHAT_SYSTEM.format(language=self.cfg.get_path("agent.language", "español"),
                                        tools=reg.catalog_compact(specs) if not last else "(ninguna: responde ya)")
            msgs, report = self.mm.build_context(conv, system, knowledge, extra)
            if last:  # sin herramientas: respuesta libre (más rápida y natural)
                reply = self.ctx.llm.chat(msgs, temperature=temp, max_tokens=self.mm.reply_tokens).strip()
                return reply or "(sin respuesta)", tools_log, report
            try:
                d = self.ctx.llm.chat_json(msgs, schema=chat_schema(specs))
            except Exception as e:  # noqa: BLE001 - si la gramática falla, respuesta libre
                self.on_event("chat_step", {"conv": conv, "error": str(e)[:200]})
                specs = []
                continue
            action, args = d.get("action"), d.get("args") or {}
            if action == "responder":
                return str(args.get("texto", "")).strip() or "(sin respuesta)", tools_log, report
            self.on_event("chat_step", {"conv": conv, "tool": action, "args": args, "thought": d.get("thought", "")})
            res = reg.call(str(action), self.ctx, args if isinstance(args, dict) else {})
            self.ctx.memory.record_tool(str(action), res.ok, res.duration, res.error)
            obs = self.mm.fit_text(res.as_text(20000), int(self.mm.budget() * 0.3))
            tools_log.append({"tool": action, "args": args, "ok": res.ok, "result": obs[:1500]})
            self.on_event("chat_step", {"conv": conv, "tool": action, "ok": res.ok, "result": obs[:600]})
            extra = "Resultados de herramientas hasta ahora (el usuario no los ve; úsalos para responder):\n" + \
                "\n\n".join(f"[{t['tool']}] {'OK' if t['ok'] else 'ERROR'}:\n{t['result']}" for t in tools_log)
            extra = self.mm.fit_text(extra, int(self.mm.budget() * 0.45))
            if action == "find_tools" and res.ok:
                mentioned += " " + res.as_text(4000)
                specs = select_tools(reg, query[-1500:], k, mentioned, core_k=core_k, offline=bool(self.cfg.get_path("offline", False)),
                                     enabled=bool(self.cfg.get_path("tools.select", True)))
        return "(sin respuesta)", tools_log, {}

    # ------------------------------------------------------------ mensajes enormes
    def _maybe_ingest(self, text: str) -> tuple[str, dict | None]:
        share = float(self.cfg.get_path("memory.big_message_share", 0.5))
        if estimate_tokens(text) <= self.mm.budget() * share:
            return text, None
        doc = self.ingest(text)
        head, tail = text[:300].strip(), text[-300:].strip()
        stored = (f"[Texto largo de ~{estimate_tokens(text)} tokens guardado en memoria como «{doc['title']}» "
                  f"({doc['fragments']} fragmentos)]\nResumen:\n{doc['summary']}\n\n"
                  f"Inicio: {head}\n…\nFinal: {tail}")
        return stored, doc

    def ingest(self, text: str, title: str | None = None, source: str = "chat") -> dict:
        """Trocea un texto grande, guarda cada fragmento en el grafo y un nodo documento con su resumen."""
        self.on_event("chat_step", {"tool": "trocear", "thought": f"Texto de ~{estimate_tokens(text)} tokens: troceando"})
        title = title or re.sub(r"\s+", " ", text.strip().split("\n", 1)[0])[:70] or "Documento"
        summary = self.mm.map_reduce(text, "Resume el texto en español en 5-10 puntos con los datos clave.", 500)
        doc = self.graph.add_node(f"{title} ({time.strftime('%Y-%m-%d %H:%M')})", "documento", summary, source)
        parts = chunk_text(text, 400, 40)
        for i, p in enumerate(parts):
            fid = self.graph.add_node(f"{title} · parte {i + 1}", "fragmento", p, source, weight=0.6)
            self.graph.add_edge(fid, doc, "parte_de", 0.6)
        return {"title": title, "node": doc, "fragments": len(parts), "summary": summary}

    # ------------------------------------------------------------ aprender
    def learn(self, text: str, source: str = "chat") -> dict:
        triples = []
        for part in self.mm.chunks(text, 0.4):
            triples += extract_triples(self.ctx.llm, part)
        res = self.graph.learn_triples(triples, source) if triples else {"nodes": 0, "edges": 0}
        res["triples"] = [f"{t['sujeto']} —{t.get('relacion', '')}→ {t.get('objeto', '')}" for t in triples][:20]
        if triples:
            self.on_event("chat_learn", res)
        return res

    def _command(self, conv: int, text: str) -> str | None:
        cmd, _, arg = text[1:].partition(" ")
        cmd, arg = cmd.lower(), arg.strip()
        if cmd in ("ayuda", "help"):
            return HELP
        if cmd in ("aprende", "learn"):
            if not arg:
                return "Escribe lo que quieres que aprenda: `/aprende Mi proyecto usa Python 3.12`"
            node = self.graph.add_node(arg[:80], "hecho", arg, f"chat:{conv}", weight=1.5)
            r = self.learn(arg, f"chat:{conv}")
            lines = "\n".join(f"- {t}" for t in r["triples"]) or "- (guardado como hecho)"
            return f"Aprendido (nodo #{node}, {r['nodes']} nodos y {r['edges']} relaciones):\n{lines}"
        if cmd in ("olvida", "forget"):
            n = self.graph.find_node(arg) if arg else None
            if not n:
                hits = self.graph.search(arg, 1) if arg else []
                n = hits[0] if hits and hits[0]["score"] > 0.5 else None
            if not n:
                return f"No encuentro «{arg}» en la memoria."
            self.graph.delete_node(n["id"])
            return f"Olvidado: [{n['type']}] {n['label']}"
        if cmd in ("memoria", "recuerda", "memory"):
            ctx_txt = self.graph.context_for(arg or text, 10, 4000)
            return ("**Lo que recuerdo:**\n" + ctx_txt) if ctx_txt else "No tengo nada sobre eso todavía."
        if cmd in ("modelos", "models"):
            from codeforge.tools.builtin.models_tools import _mm

            mm = _mm(self.ctx)
            rows = [m for m in mm.scan() if not arg or m["kind"] == arg]
            act = [f"- **{role}**: {v if isinstance(v, str) else ', '.join(x['path'] if isinstance(x, dict) else x for x in v)}"
                   for role, v in mm.active().items() if v]
            lst = [f"- {'★ ' if m['active'] else ''}`{m['name']}` · {m['kind']}"
                   + "".join(f" · {x}" for x in (m["family"], m["params"], m["quant"], m["size_h"]) if x) for m in rows[:60]]
            return ("**Activos:**\n" + ("\n".join(act) or "- (ninguno)") + f"\n\n**Instalados ({len(rows)}):**\n"
                    + ("\n".join(lst) or "- (ninguno)") + "\n\nGestiónalos en Configuración → Modelos.")
        if cmd in ("resumen", "tokens"):
            i = self.mm.info(conv)
            return (f"**Conversación:** {i['stored_messages']} mensajes, ~{i['stored_tokens']} tokens guardados.\n"
                    f"**Contexto del modelo:** {i['n_ctx']} tokens (≈{i['budget']} para la entrada).\n"
                    f"**Resumen de lo antiguo:**\n{i['summary'] or '(aún no ha hecho falta resumir)'}")
        return None


def conversation_export(mm, conv: int) -> str:
    info = mm.info(conv)
    lines = [f"# {info['title']}", ""]
    for m in mm.messages(conv):
        who = {"user": "Tú", "assistant": "CodeForge"}.get(m["role"], m["role"])
        lines += [f"**{who}** · {time.strftime('%Y-%m-%d %H:%M', time.localtime(m['ts']))}", "", m["content"], ""]
    return "\n".join(lines)


__all__ = ["ChatSession", "extract_triples", "chat_schema", "conversation_export", "TRIPLES_SCHEMA"]
