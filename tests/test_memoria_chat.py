"""1.4: grafo de conocimiento, gestor de memoria/tokens, chat y biblioteca de 100 herramientas de IA."""
from __future__ import annotations

from codeforge.chat import ChatSession, chat_schema
from codeforge.memmanager import chunk_text, estimate_tokens
from codeforge.toolselect import select_tools
from test_codeforge import make_ctx


def _model(messages):
    last, system = messages[-1]["content"], messages[0]["content"]
    if "tripletas" in last:
        return {"triples": [{"sujeto": "Joseba", "relacion": "prefiere", "objeto": "Python", "tipo_sujeto": "persona"}]}
    if "Resume" in last or "Actualiza el resumen" in last:
        return "resumen"
    if system.startswith("Eres CodeForge, un asistente") and "(ninguna" not in system:
        if "media" in last and "Resultados de herramientas" not in last:
            return {"thought": "t", "action": "stats_summary", "args": {"values": [1, 2, 3]}}
        return {"thought": "t", "action": "responder", "args": {"texto": "hecho"}}
    return "libre"


def test_ia_library_has_100_tools_and_selection_limits_them(tmp_path):
    ctx = make_ctx(tmp_path, _model)
    ia = [s for s in ctx.registry.tools.values() if "ia" in s.tags]
    assert len(ia) == 100
    sel = select_tools(ctx.registry, "agrupa estos textos por tema", 5)
    names = {s.name for s in sel}
    assert "cluster_texts" in names and sum("ia" in s.tags for s in sel) == 5
    assert "find_tools" in names
    assert len(chat_schema(sel)["anyOf"]) == len(sel) + 1
    ctx.close()


def test_chunking_and_graph(tmp_path):
    text = "\n\n".join(f"Párrafo {i}. " + "palabra " * 120 for i in range(30))
    parts = chunk_text(text, 200, 20)
    assert len(parts) > 5 and all(estimate_tokens(p) <= 230 for p in parts)
    ctx = make_ctx(tmp_path, _model)
    g = ctx.graph
    a = g.add_node("CodeForge", "proyecto", "agente local")
    assert g.add_node("codeforge", "proyecto") == a  # se refuerza, no se duplica
    g.add_edge("CodeForge", "llama.cpp", "usa")
    assert "llama.cpp" in g.context_for("¿qué usa CodeForge?")
    b = g.add_node("Code Forge", "proyecto")
    g.merge_nodes(a, b)
    data = g.export()
    g.clear()
    assert g.import_data(data) == {"nodes": 2, "edges": 1}
    ctx.close()


def test_chat_learns_uses_tools_and_stays_within_budget(tmp_path):
    ctx = make_ctx(tmp_path, _model)
    ctx.cfg["llm"]["n_ctx"] = 2048
    ctx.cfg["llm"]["max_tokens"] = 256
    chat = ChatSession(ctx)
    r = chat.send(None, "Me llamo Joseba y prefiero programar en Python siempre")
    conv = r["conv"]
    assert r["learned"]["edges"] == 1 and ctx.graph.find_node("Joseba")
    r = chat.send(conv, "calcula la media de 1 2 3")
    assert [t["tool"] for t in r["tools"]] == ["stats_summary"] and r["reply"] == "hecho"
    big = "\n\n".join(f"Sección {i}: " + "historia de la informática " * 30 for i in range(80))
    r = chat.send(conv, big)
    assert r["document"]["fragments"] > 5
    for i in range(15):
        r = chat.send(conv, f"¿pregunta {i}? " + "relleno " * 80)
    assert r["report"]["used_tokens"] <= r["report"]["budget"]
    assert ctx.memmanager.info(conv)["summary"]  # lo antiguo se resumió
    assert "Aprendido" in chat.send(conv, "/aprende El servidor se llama atlas")["reply"]
    assert "atlas" in chat.send(conv, "/memoria servidor")["reply"]
    assert "Olvidado" in chat.send(conv, "/olvida Joseba")["reply"]
    biggest = max(sum(estimate_tokens(m["content"]) for m in call) for call in ctx.llm.calls)
    assert biggest <= ctx.memmanager.budget()
    ctx.close()
