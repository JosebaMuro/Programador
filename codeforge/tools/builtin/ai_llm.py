"""Biblioteca IA · tareas con el modelo local (12 herramientas). Los textos grandes se procesan
por partes con el gestor de memoria, así nunca se supera el contexto del modelo."""
from __future__ import annotations

import json

from codeforge.memmanager import MemoryManager
from codeforge.tools.aikit import load_text
from codeforge.tools.base import tool

T = ["ia", "llm"]
TXT = {"text": {"type": "string", "description": "texto (o usa path)"},
       "path": {"type": "string", "description": "fichero del workspace"}}


def _mm(ctx) -> MemoryManager:
    return ctx.memmanager


def _ask(ctx, system: str, user: str, max_tokens: int = 900, temperature: float = 0.2) -> str:
    return ctx.llm.chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                        max_tokens=max_tokens, temperature=temperature).strip()


@tool("llm_complete", "Pide al modelo local una respuesta libre a una instrucción",
      params={"prompt": {"type": "string"}, "system": {"type": "string"}, "max_tokens": {"type": "integer"},
              "temperature": {"type": "number"}}, required=["prompt"], tags=T)
def llm_complete(ctx, prompt, system="Eres un asistente experto y preciso.", max_tokens=900, temperature=0.3):
    return _ask(ctx, system, _mm(ctx).fit_text(prompt, _mm(ctx).budget() - 200), max_tokens, temperature)


@tool("llm_summarize", "Resume un texto de CUALQUIER tamaño (lo trocea y combina los resúmenes)",
      params={**TXT, "style": {"type": "string", "description": "breve|puntos|detallado"}}, tags=T)
def llm_summarize(ctx, text=None, path=None, style="puntos"):
    return _mm(ctx).map_reduce(load_text(ctx, text, path),
                               f"Resume el texto en español con estilo '{style}'. Conserva datos concretos.")


@tool("llm_classify", "Clasifica un texto en una de las etiquetas dadas (con confianza y motivo)",
      params={"text": {"type": "string"}, "labels": {"type": "array"}}, required=["text", "labels"], tags=T)
def llm_classify(ctx, text, labels):
    labels = [str(x) for x in labels]
    return ctx.llm.chat_json([{"role": "user", "content": f"Clasifica el texto en una etiqueta de {labels}.\n"
                               f"Texto: {_mm(ctx).fit_text(text, 2500)}\nJSON {{label, confidence (0-1), reason}}"}],
                             schema={"type": "object", "required": ["label", "confidence", "reason"], "properties": {
                                 "label": {"type": "string", "enum": labels}, "confidence": {"type": "number"},
                                 "reason": {"type": "string", "maxLength": 300}}})


@tool("llm_extract", "Extrae datos estructurados de un texto según los campos pedidos (JSON)",
      params={**TXT, "fields": {"type": "object", "description": "{campo: descripción}"}}, required=["fields"], tags=T)
def llm_extract(ctx, fields, text=None, path=None):
    t = load_text(ctx, text, path)
    schema = {"type": "object", "properties": {k: {"type": ["string", "number", "boolean", "array", "null"]} for k in fields},
              "required": list(fields)}
    return ctx.llm.chat_json([{"role": "user", "content": "Extrae estos campos (null si no aparecen): "
                               f"{json.dumps(fields, ensure_ascii=False)}\n\nTexto:\n{_mm(ctx).fit_text(t, 3000)}"}],
                             schema=schema)


@tool("llm_translate", "Traduce un texto (de cualquier tamaño) al idioma indicado",
      params={**TXT, "to": {"type": "string"}}, required=["to"], tags=T)
def llm_translate(ctx, to, text=None, path=None):
    mm = _mm(ctx)
    parts = mm.chunks(load_text(ctx, text, path), 0.35)
    return "\n".join(_ask(ctx, f"Traduce al {to}. Devuelve solo la traducción, conservando el formato.", p,
                          max_tokens=min(2000, mm.budget() // 2)) for p in parts)


@tool("llm_rewrite", "Reescribe un texto con otro estilo o tono (formal, sencillo, técnico, persuasivo…)",
      params={**TXT, "style": {"type": "string"}}, required=["style"], tags=T)
def llm_rewrite(ctx, style, text=None, path=None):
    mm = _mm(ctx)
    return "\n".join(_ask(ctx, f"Reescribe el texto con estilo: {style}. Devuelve solo el texto.", p, 1500)
                     for p in mm.chunks(load_text(ctx, text, path), 0.35))


@tool("llm_answer_from_text", "Responde una pregunta usando solo un texto dado (aunque sea muy largo)",
      params={**TXT, "question": {"type": "string"}}, required=["question"], tags=T)
def llm_answer_from_text(ctx, question, text=None, path=None):
    return _mm(ctx).map_reduce(load_text(ctx, text, path),
                               f"Extrae del texto lo que responda a: «{question}». Si no hay nada, di 'sin datos'. "
                               "Al combinar, da la respuesta final.")


@tool("llm_critique", "Revisión crítica de un texto, idea o código: problemas, riesgos y mejoras",
      params={**TXT, "focus": {"type": "string"}}, tags=T)
def llm_critique(ctx, text=None, path=None, focus="calidad general"):
    return _mm(ctx).map_reduce(load_text(ctx, text, path),
                               f"Haz una revisión crítica centrada en {focus}: lista problemas concretos, riesgos y mejoras.")


@tool("llm_brainstorm", "Genera una lista de ideas sobre un tema",
      params={"topic": {"type": "string"}, "count": {"type": "integer"}}, required=["topic"], tags=T)
def llm_brainstorm(ctx, topic, count=10):
    r = ctx.llm.chat_json([{"role": "user", "content": f"Genera {count} ideas variadas y concretas sobre: {topic}. JSON {{ideas: []}}"}],
                          schema={"type": "object", "required": ["ideas"], "properties": {
                              "ideas": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 30}}})
    return r.get("ideas", [])


@tool("llm_compare", "Compara dos opciones y recomienda una (ventajas, inconvenientes y veredicto)",
      params={"a": {"type": "string"}, "b": {"type": "string"}, "criteria": {"type": "string"}},
      required=["a", "b"], tags=T)
def llm_compare(ctx, a, b, criteria="idoneidad general"):
    return ctx.llm.chat_json([{"role": "user", "content": f"Compara A y B según {criteria}.\nA: {a}\nB: {b}\n"
                               "JSON {pros_a, cons_a, pros_b, cons_b, winner (A|B|empate), reason}"}],
                             schema={"type": "object", "required": ["winner", "reason"], "properties": {
                                 "pros_a": {"type": "array", "items": {"type": "string"}},
                                 "cons_a": {"type": "array", "items": {"type": "string"}},
                                 "pros_b": {"type": "array", "items": {"type": "string"}},
                                 "cons_b": {"type": "array", "items": {"type": "string"}},
                                 "winner": {"type": "string", "enum": ["A", "B", "empate"]},
                                 "reason": {"type": "string", "maxLength": 600}}})


@tool("llm_extract_triples", "Extrae conocimiento (sujeto, relación, objeto) de un texto y, si se pide, lo guarda en el grafo de memoria",
      params={**TXT, "save": {"type": "boolean"}}, tags=T + ["memoria"])
def llm_extract_triples(ctx, text=None, path=None, save=True):
    from codeforge.chat import extract_triples

    t = load_text(ctx, text, path)
    triples = []
    for part in _mm(ctx).chunks(t, 0.4):
        triples += extract_triples(ctx.llm, part)
    out = {"triples": triples}
    if save and triples:
        out["saved"] = ctx_graph(ctx).learn_triples(triples, "herramienta")
    return out


def ctx_graph(ctx):
    return ctx.graph


@tool("prompt_template", "Rellena una plantilla de prompt con variables {nombre} y la ejecuta (opcional)",
      params={"template": {"type": "string"}, "variables": {"type": "object"}, "run": {"type": "boolean"}},
      required=["template"], tags=T)
def prompt_template(ctx, template, variables=None, run=False):
    filled = template.format(**(variables or {}))
    return _ask(ctx, "Eres un asistente experto.", filled) if run else filled
