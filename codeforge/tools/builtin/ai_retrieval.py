"""Biblioteca IA · embeddings, búsqueda semántica y RAG (10 herramientas)."""
from __future__ import annotations

import json
import math
import random
import re
import time

from codeforge.memmanager import chunk_text
from codeforge.tools.aikit import cos_dense, load_text, stopwords_for, words
from codeforge.tools.base import ToolResult, tool

T = ["ia", "rag"]
TEXT_EXT = {".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".html", ".htm", ".yaml", ".yml", ".rst",
            ".java", ".kt", ".c", ".h", ".cpp", ".go", ".rs", ".sql", ".sh", ".toml", ".ini", ".xml"}


def _emb(ctx, text: str) -> list[float]:
    return ctx.llm.embed(text[:6000])


def _index_path(ctx, name: str):
    d = ctx.workspace / ".codeforge" / "indexes"
    d.mkdir(parents=True, exist_ok=True)
    return d / (re.sub(r"[^\w.-]", "_", name)[:60] + ".json")


@tool("embed_text", "Vector de embedding de un texto (con el modelo local)",
      params={"text": {"type": "string"}}, required=["text"], tags=T)
def embed_text(ctx, text):
    v = _emb(ctx, text)
    return {"dim": len(v), "vector": [round(x, 5) for x in v]}


@tool("semantic_search", "Ordena una lista de textos por parecido semántico con la consulta",
      params={"query": {"type": "string"}, "texts": {"type": "array"}, "top": {"type": "integer"}},
      required=["query", "texts"], tags=T)
def semantic_search(ctx, query, texts, top=5):
    q = _emb(ctx, query)
    scored = sorted(((cos_dense(q, _emb(ctx, str(t))), i, t) for i, t in enumerate(texts)), reverse=True)
    return [{"index": i, "score": round(s, 4), "text": str(t)[:500]} for s, i, t in scored[:top]]


@tool("build_index", "Indexa documentos del workspace (troceados + embeddings + BM25) para búsquedas y RAG",
      params={"name": {"type": "string"}, "path": {"type": "string", "description": "fichero o carpeta"},
              "chunk_tokens": {"type": "integer"}}, required=["name", "path"], tags=T)
def build_index(ctx, name, path, chunk_tokens=350):
    root = ctx.policy.check_path(path, False)
    files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_EXT
                                            and ".codeforge" not in p.parts and ".venv" not in p.parts]
    chunks = []
    for f in files[:500]:
        try:
            txt = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for i, c in enumerate(chunk_text(txt, chunk_tokens, 30)):
            if c.strip():
                chunks.append({"file": str(f.relative_to(ctx.workspace)) if ctx.workspace in f.parents else str(f),
                               "i": i, "text": c, "emb": _emb(ctx, c), "terms": words(c)})
    idx = {"name": name, "created": time.time(), "chunks": chunks}
    _index_path(ctx, name).write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    return f"Índice '{name}': {len(files)} ficheros, {len(chunks)} fragmentos"


def _load_index(ctx, name):
    p = _index_path(ctx, name)
    if not p.exists():
        raise FileNotFoundError(f"no existe el índice '{name}' (créalo con build_index)")
    return json.loads(p.read_text(encoding="utf-8"))


def _bm25(chunks, query, k1=1.5, b=0.75):
    q = [w for w in words(query) if w not in stopwords_for(query)] or words(query)
    n = len(chunks)
    avg = sum(len(c["terms"]) for c in chunks) / (n or 1)
    df = {w: sum(1 for c in chunks if w in c["terms"]) for w in set(q)}
    out = []
    for c in chunks:
        tl = len(c["terms"]) or 1
        s = 0.0
        for w in q:
            f = c["terms"].count(w)
            if f:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * tl / avg))
        out.append(s)
    return out


def _hybrid(ctx, idx, query, top):
    chunks = idx["chunks"]
    if not chunks:
        return []
    q = _emb(ctx, query)
    bm = _bm25(chunks, query)
    mx = max(bm) or 1
    scored = sorted(((0.6 * cos_dense(q, c["emb"]) + 0.4 * bm[i] / mx, c) for i, c in enumerate(chunks)),
                    key=lambda x: -x[0])
    return [{"score": round(s, 4), "file": c["file"], "chunk": c["i"], "text": c["text"]} for s, c in scored[:top]]


@tool("query_index", "Búsqueda híbrida (semántica + BM25) en un índice creado con build_index",
      params={"name": {"type": "string"}, "query": {"type": "string"}, "top": {"type": "integer"}},
      required=["name", "query"], tags=T)
def query_index(ctx, name, query, top=5):
    return _hybrid(ctx, _load_index(ctx, name), query, top)


@tool("bm25_search", "Búsqueda por palabras clave (BM25) en una lista de textos",
      params={"query": {"type": "string"}, "texts": {"type": "array"}, "top": {"type": "integer"}},
      required=["query", "texts"], tags=T)
def bm25_search(ctx, query, texts, top=5):
    chunks = [{"terms": words(str(t))} for t in texts]
    sc = _bm25(chunks, query)
    order = sorted(range(len(texts)), key=lambda i: -sc[i])[:top]
    return [{"index": i, "score": round(sc[i], 4), "text": str(texts[i])[:500]} for i in order]


@tool("rag_answer", "Responde una pregunta con los fragmentos más relevantes de un índice (RAG local, con citas)",
      params={"name": {"type": "string"}, "question": {"type": "string"}, "top": {"type": "integer"}},
      required=["name", "question"], tags=T)
def rag_answer(ctx, name, question, top=4):
    hits = _hybrid(ctx, _load_index(ctx, name), question, top)
    if not hits:
        return ToolResult(False, error="el índice está vacío")
    ctx_txt = "\n\n".join(f"[{i + 1}] ({h['file']}#{h['chunk']})\n{h['text'][:1800]}" for i, h in enumerate(hits))
    ans = ctx.llm.chat([{"role": "system", "content": "Responde solo con la información de las fuentes y cítalas como [n]. "
                                                      "Si no está, dilo."},
                        {"role": "user", "content": f"Fuentes:\n{ctx_txt}\n\nPregunta: {question}"}], max_tokens=700)
    return {"answer": ans, "sources": [f"[{i + 1}] {h['file']}#{h['chunk']}" for i, h in enumerate(hits)]}


@tool("cluster_texts", "Agrupa textos por tema (k-means sobre embeddings)",
      params={"texts": {"type": "array"}, "k": {"type": "integer"}}, required=["texts"], tags=T)
def cluster_texts(ctx, texts, k=3):
    vecs = [_emb(ctx, str(t)) for t in texts]
    k = max(1, min(k, len(vecs)))
    rng = random.Random(0)
    cents = [vecs[i] for i in rng.sample(range(len(vecs)), k)]
    assign = [0] * len(vecs)
    for _ in range(25):
        assign = [max(range(k), key=lambda c: cos_dense(v, cents[c])) for v in vecs]
        for c in range(k):
            mem = [vecs[i] for i in range(len(vecs)) if assign[i] == c]
            if mem:
                cents[c] = [sum(x) / len(mem) for x in zip(*mem)]
    groups: dict[int, list] = {}
    for i, a in enumerate(assign):
        groups.setdefault(a, []).append(str(texts[i])[:200])
    return [{"cluster": c, "size": len(g), "items": g} for c, g in sorted(groups.items())]


@tool("deduplicate_texts", "Elimina textos casi duplicados (similitud semántica por encima de un umbral)",
      params={"texts": {"type": "array"}, "threshold": {"type": "number"}}, required=["texts"], tags=T)
def deduplicate_texts(ctx, texts, threshold=0.92):
    kept, vecs, removed = [], [], []
    for t in texts:
        v = _emb(ctx, str(t))
        if any(cos_dense(v, w) >= threshold for w in vecs):
            removed.append(t)
        else:
            kept.append(t)
            vecs.append(v)
    return {"kept": kept, "removed": len(removed)}


@tool("rerank", "Reordena resultados de búsqueda pidiendo al LLM que puntúe su relevancia (0-10)",
      params={"query": {"type": "string"}, "texts": {"type": "array"}, "top": {"type": "integer"}},
      required=["query", "texts"], tags=T)
def rerank(ctx, query, texts, top=5):
    scored = []
    for i, t in enumerate(texts[:20]):
        try:
            r = ctx.llm.chat_json([{"role": "user", "content": f"Consulta: {query}\nTexto: {str(t)[:1500]}\n"
                                    "¿Qué relevancia tiene el texto para la consulta? JSON {\"score\": 0-10}"}],
                                  schema={"type": "object", "properties": {"score": {"type": "integer"}}, "required": ["score"]})
            s = float(r.get("score", 0))
        except Exception:  # noqa: BLE001
            s = 0.0
        scored.append((s, i, t))
    scored.sort(key=lambda x: -x[0])
    return [{"index": i, "score": s, "text": str(t)[:500]} for s, i, t in scored[:top]]


@tool("similarity_matrix", "Matriz de similitud semántica entre varios textos",
      params={"texts": {"type": "array"}}, required=["texts"], tags=T)
def similarity_matrix(ctx, texts):
    vecs = [_emb(ctx, str(t)) for t in texts[:30]]
    return [[round(cos_dense(a, b), 3) for b in vecs] for a in vecs]
