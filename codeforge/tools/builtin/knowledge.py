"""Grafo de código, memoria a largo plazo e interacción con el usuario."""
from __future__ import annotations

from codeforge.codegraph import CodeGraph
from codeforge.tools.base import ToolResult, tool


def _graph(ctx, rebuild: bool = False) -> CodeGraph:
    g = ctx.extras.get("codegraph")
    if g is None or rebuild or ctx.touched_files - ctx.extras.get("graph_seen", set()):
        g = CodeGraph(ctx.workspace).build()
        ctx.extras["codegraph"] = g
        ctx.extras["graph_seen"] = set(ctx.touched_files)
        g.save(ctx.workspace / ".codeforge" / "codegraph.json")
    return g


@tool("code_graph", "Consulta el grafo del código: query=summary|find|callers|callees|impact",
      params={"query": {"type": "string"}, "name": {"type": "string", "description": "símbolo o fichero"},
              "path": {"type": "string", "description": "subdirectorio a analizar"}},
      required=["query"])
def code_graph(ctx, query, name="", path=None):
    g = CodeGraph(ctx.policy.check_path(path, False)).build() if path else _graph(ctx)
    if query == "summary":
        return g.summary()
    if not name:
        return ToolResult(False, error="Esta consulta necesita 'name'")
    fn = {"find": g.find, "callers": g.callers, "callees": g.callees, "impact": g.impact}.get(query)
    if not fn:
        return ToolResult(False, error=f"Consulta desconocida: {query}")
    res = fn(name)
    if query == "find":
        return [{"id": n, **g.nodes[n]} for n in res]
    return res or "Sin resultados"


@tool("repo_map", "Mapa del proyecto: ficheros más importantes con sus clases y funciones (firma y línea)",
      params={"path": {"type": "string", "description": "subdirectorio (opcional)"},
              "max_chars": {"type": "integer"}})
def repo_map(ctx, path=None, max_chars=4000):
    g = CodeGraph(ctx.policy.check_path(path, False)).build() if path else _graph(ctx)
    return g.repo_map(int(max_chars or 4000)) or "No hay código en el workspace todavía"


@tool("remember", "Guarda en memoria a largo plazo una lección o un hecho (kind=lesson|fact)",
      params={"text": {"type": "string"}, "kind": {"type": "string"}, "key": {"type": "string"}},
      required=["text"])
def remember(ctx, text, kind="lesson", key=None):
    if kind == "fact":
        ctx.memory.set_fact(key or text[:40], text)
        ctx.graph.add_node(key or text[:80], "hecho", text, "agente")
    else:
        ctx.memory.add_lesson(text, ["manual"])
        ctx.graph.add_node(text[:80], "lección", text, "agente")
    return "Guardado en memoria (y en el grafo)"


@tool("recall", "Busca en la memoria a largo plazo lecciones y procedimientos relevantes",
      params={"query": {"type": "string"}}, required=["query"])
def recall(ctx, query):
    return {"lessons": ctx.memory.search_lessons(query, 8), "skills": ctx.memory.search_skills(query, 3),
            "facts": ctx.memory.get_facts(), "graph": ctx.graph.context_for(query, 8, 3000)}


@tool("graph_link", "Guarda conocimiento en el grafo de memoria: una relación sujeto —relación→ objeto (o un nodo suelto)",
      params={"subject": {"type": "string"}, "relation": {"type": "string"}, "object": {"type": "string"},
              "subject_type": {"type": "string", "description": "concepto|hecho|persona|proyecto|herramienta|preferencia…"},
              "object_type": {"type": "string"}, "detail": {"type": "string"}},
      required=["subject"], tags=["memoria"])
def graph_link(ctx, subject, relation="relacionado_con", object="", subject_type="concepto", object_type="concepto",
               detail=""):
    r = ctx.graph.learn_triples([{"sujeto": subject, "relacion": relation, "objeto": object, "tipo_sujeto": subject_type,
                                  "tipo_objeto": object_type, "detalle": detail}], "agente")
    return f"Grafo actualizado ({r['nodes']} nodos, {r['edges']} relaciones)"


@tool("graph_search", "Busca en el grafo de memoria (conceptos, hechos, documentos…) y muestra sus relaciones",
      params={"query": {"type": "string"}, "k": {"type": "integer"}}, required=["query"], tags=["memoria"])
def graph_search(ctx, query, k=8):
    return ctx.graph.context_for(query, k, 4000) or "Nada relacionado en el grafo"


@tool("find_tools", "Busca entre TODAS las herramientas (incluidas las 100 de IA) las útiles para algo; después podrás usarlas",
      params={"need": {"type": "string", "description": "qué quieres hacer"}}, required=["need"], tags=["meta"])
def find_tools(ctx, need):
    from codeforge.toolselect import rank_tools

    best = [s for sc, s in rank_tools(ctx.registry, need)[:8] if sc > 0]
    return "\n".join(s.describe() for s in best) or "Ninguna herramienta encaja; puedes crearla con create_tool"


@tool("ask_user", "Pregunta algo al usuario cuando falta información imprescindible (úsalo con moderación)",
      params={"question": {"type": "string"}}, required=["question"])
def ask_user(ctx, question):
    if ctx.ask is None:
        return ToolResult(False, error="Modo desatendido: decide tú con la opción más razonable y documéntala.")
    return ctx.ask(question)
