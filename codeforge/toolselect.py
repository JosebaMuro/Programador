"""Selección de herramientas relevantes.

Con más de 130 herramientas, meter todas en el prompt (y en la gramática JSON) desborda el contexto
de un modelo pequeño y lo hace más lento. Se envían siempre las herramientas básicas y solo las
``k`` herramientas de la biblioteca de IA (etiqueta ``ia``) más relevantes para la consulta. El
modelo puede pedir otras con ``find_tools``: las que aparecen en los últimos resultados se añaden.
"""
from __future__ import annotations

import re
import unicodedata

from codeforge.memory import cosine


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _stems(text: str) -> set[str]:
    """Palabras normalizadas recortadas a 5 letras (resumir/resumen, cluster/clusteres…)."""
    return {w[:5] for w in re.findall(r"[a-z0-9]{3,}", _norm(text).replace("_", " "))}


def _doc(spec) -> str:
    return f"{spec.name.replace('_', ' ')} {spec.description} {' '.join(spec.tags)} {' '.join(spec.params)}"


def rank_tools(registry, query: str, specs=None, embed=None) -> list[tuple[float, object]]:
    """Ordena herramientas por parecido con la consulta (palabras + embeddings)."""
    specs = list(registry.tools.values()) if specs is None else list(specs)
    q = _stems(query)
    qv = embed(query[:2000]) if embed else None
    cache = registry.__dict__.setdefault("_sel_emb", {})
    out = []
    for s in specs:
        terms = _stems(_doc(s))
        lex = len(q & terms) / (len(q) ** 0.5 * len(terms) ** 0.5 or 1)
        if _stems(s.name) <= q:  # nombra la herramienta
            lex += 0.5
        sim = 0.0
        if qv is not None:
            key = (s.name, s.description)
            if key not in cache:
                cache[key] = embed(_doc(s))
            sim = cosine(qv, cache[key])
        out.append((0.7 * lex + 0.3 * sim, s))
    out.sort(key=lambda x: -x[0])
    return out


# Siempre disponibles cuando se limitan también las básicas (modo chat o contexto pequeño)
ALWAYS = ("find_tools", "read_file", "list_dir", "run_python", "web_search", "graph_search", "edit_file", "write_file",
          "run_tests", "run_shell")


def select_tools(registry, query: str, k: int = 10, mentioned: str = "", embed=None, enabled: bool = True,
                 core_k: int | None = None, offline: bool = False) -> list:
    out = _select(registry, query, k, mentioned, embed, enabled, core_k)
    if offline:
        from codeforge.tools.base import NETWORK_TOOLS

        out = [s for s in out if s.name not in NETWORK_TOOLS]
    return out


def _select(registry, query: str, k: int = 10, mentioned: str = "", embed=None, enabled: bool = True,
            core_k: int | None = None) -> list:
    """Herramientas básicas + las ``k`` de IA más relevantes + las mencionadas en ``mentioned``.
    Con ``core_k`` las básicas también se limitan a las ``core_k`` más relevantes (más ``ALWAYS``)."""
    tools = registry.tools
    if not enabled:
        return list(tools.values())
    core = [s for s in tools.values() if "ia" not in s.tags]
    if core_k is not None:
        keep = {s.name for _, s in rank_tools(registry, query, core, embed)[:core_k]} | set(ALWAYS)
        core = [s for s in core if s.name in keep or (mentioned and re.search(rf"\b{re.escape(s.name)}\b", mentioned))]
    ia = [s for s in tools.values() if "ia" in s.tags]
    chosen = {s.name: s for _, s in rank_tools(registry, query, ia, embed)[:k]}
    if mentioned:
        for s in ia:
            if s.name not in chosen and re.search(rf"\b{re.escape(s.name)}\b", mentioned):
                chosen[s.name] = s
    return core + list(chosen.values())
