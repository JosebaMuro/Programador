"""Biblioteca IA · procesamiento de lenguaje natural (20 herramientas, sin dependencias)."""
from __future__ import annotations

import difflib
import math
import re
import unicodedata

from codeforge.memmanager import chunk_text, estimate_tokens
from codeforge.tools.aikit import (NEG, NEGATORS, POS, cos_sparse, detect_lang, load_text, sentences,
                                   stopwords_for, strip_accents, tf, tfidf_vectors, words)
from codeforge.tools.base import tool

T = ["ia", "texto"]
TXT = {"text": {"type": "string", "description": "texto (o usa path)"},
       "path": {"type": "string", "description": "fichero del workspace con el texto"}}


@tool("tokenize_words", "Divide un texto en palabras (tokens) y devuelve la lista y el total", params=TXT, tags=T)
def tokenize_words(ctx, text=None, path=None):
    ws = words(load_text(ctx, text, path), lower=False)
    return {"count": len(ws), "tokens": ws[:2000]}


@tool("split_sentences", "Divide un texto en frases", params=TXT, tags=T)
def split_sentences(ctx, text=None, path=None):
    s = sentences(load_text(ctx, text, path))
    return {"count": len(s), "sentences": s[:500]}


@tool("word_frequencies", "Palabras más frecuentes de un texto (sin palabras vacías)",
      params={**TXT, "top": {"type": "integer"}, "keep_stopwords": {"type": "boolean"}}, tags=T)
def word_frequencies(ctx, text=None, path=None, top=30, keep_stopwords=False):
    t = load_text(ctx, text, path)
    stop = set() if keep_stopwords else stopwords_for(t)
    freq: dict[str, int] = {}
    for w in words(t):
        if w not in stop and len(w) > 1:
            freq[w] = freq.get(w, 0) + 1
    return sorted(freq.items(), key=lambda x: -x[1])[:top]


@tool("ngrams", "N-gramas más frecuentes (bigramas, trigramas…) de un texto",
      params={**TXT, "n": {"type": "integer"}, "top": {"type": "integer"}}, tags=T)
def ngrams(ctx, text=None, path=None, n=2, top=25):
    ws = words(load_text(ctx, text, path))
    c: dict[str, int] = {}
    for i in range(len(ws) - n + 1):
        g = " ".join(ws[i:i + n])
        c[g] = c.get(g, 0) + 1
    return sorted(c.items(), key=lambda x: -x[1])[:top]


@tool("extract_keywords", "Palabras clave de un texto por TF-IDF (frente a sus propias frases)",
      params={**TXT, "top": {"type": "integer"}}, tags=T)
def extract_keywords(ctx, text=None, path=None, top=15):
    t = load_text(ctx, text, path)
    stop = stopwords_for(t)
    sents = sentences(t) or [t]
    vecs, idf = tfidf_vectors(sents, stop)
    score: dict[str, float] = {}
    for v in vecs:
        for w, x in v.items():
            if len(w) > 2 and not w.isdigit():
                score[w] = score.get(w, 0) + x
    return [w for w, _ in sorted(score.items(), key=lambda x: -x[1])[:top]]


@tool("summarize_extractive", "Resumen extractivo (TextRank): las frases más representativas, sin usar el LLM",
      params={**TXT, "count": {"type": "integer", "description": "número de frases"}}, tags=T)
def summarize_extractive(ctx, text=None, path=None, count=5):
    t = load_text(ctx, text, path)
    k = int(count or 5)
    sents = sentences(t)
    if len(sents) <= k:
        return " ".join(sents)
    vecs, _ = tfidf_vectors(sents, stopwords_for(t))
    n = len(sents)
    sim = [[cos_sparse(vecs[i], vecs[j]) if i != j else 0.0 for j in range(n)] for i in range(n)]
    rank = [1.0] * n
    for _ in range(30):
        rank = [0.15 + 0.85 * sum(sim[j][i] / (sum(sim[j]) or 1) * rank[j] for j in range(n)) for i in range(n)]
    best = sorted(sorted(range(n), key=lambda i: -rank[i])[:k])
    return " ".join(sents[i] for i in best)


@tool("text_similarity", "Similitud entre dos textos (coseno TF-IDF, 0-1)",
      params={"a": {"type": "string"}, "b": {"type": "string"}}, required=["a", "b"], tags=T)
def text_similarity(ctx, a, b):
    vecs, _ = tfidf_vectors([a, b], stopwords_for(a + " " + b))
    return round(cos_sparse(vecs[0], vecs[1]), 4)


@tool("jaccard_similarity", "Similitud de Jaccard entre los conjuntos de palabras de dos textos",
      params={"a": {"type": "string"}, "b": {"type": "string"}}, required=["a", "b"], tags=T)
def jaccard_similarity(ctx, a, b):
    sa, sb = set(words(a)), set(words(b))
    return round(len(sa & sb) / (len(sa | sb) or 1), 4)


@tool("edit_distance", "Distancia de edición (Levenshtein) y ratio de parecido entre dos cadenas",
      params={"a": {"type": "string"}, "b": {"type": "string"}}, required=["a", "b"], tags=T)
def edit_distance(ctx, a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return {"distance": prev[-1], "ratio": round(difflib.SequenceMatcher(None, a, b).ratio(), 4)}


@tool("fuzzy_match", "Busca las opciones más parecidas a una consulta (tolerante a erratas)",
      params={"query": {"type": "string"}, "choices": {"type": "array", "description": "lista de cadenas"},
              "top": {"type": "integer"}}, required=["query", "choices"], tags=T)
def fuzzy_match(ctx, query, choices, top=5):
    q = strip_accents(query.lower())
    scored = [(difflib.SequenceMatcher(None, q, strip_accents(str(c).lower())).ratio(), c) for c in choices]
    return [{"choice": c, "score": round(s, 3)} for s, c in sorted(scored, key=lambda x: -x[0])[:top]]


@tool("detect_language", "Detecta el idioma de un texto (es, en, fr, de, it, pt)", params=TXT, tags=T)
def detect_language(ctx, text=None, path=None):
    lang, scores = detect_lang(load_text(ctx, text, path))
    return {"language": lang, "scores": scores}


@tool("sentiment", "Polaridad de un texto (-1 negativo … +1 positivo) con léxico es/en y negaciones",
      params=TXT, tags=T)
def sentiment(ctx, text=None, path=None):
    ws = words(load_text(ctx, text, path))
    pos = neg = 0
    for i, w in enumerate(ws):
        flip = any(x in NEGATORS for x in ws[max(0, i - 3):i])
        if w in POS:
            neg, pos = (neg + 1, pos) if flip else (neg, pos + 1)
        elif w in NEG:
            pos, neg = (pos + 1, neg) if flip else (pos, neg + 1)
    score = (pos - neg) / max(pos + neg, 1)
    label = "positivo" if score > 0.15 else "negativo" if score < -0.15 else "neutro"
    return {"score": round(score, 3), "label": label, "positive_hits": pos, "negative_hits": neg}


@tool("readability", "Legibilidad del texto (Fernández-Huerta para español, Flesch para inglés)",
      params=TXT, tags=T)
def readability(ctx, text=None, path=None):
    t = load_text(ctx, text, path)
    ws, ss = words(t), sentences(t) or [t]
    syl = sum(max(1, len(re.findall(r"[aeiouáéíóúüy]+", w))) for w in ws)
    n_w = len(ws) or 1
    lang = detect_lang(t)[0]
    if lang == "es":
        score = 206.84 - 60 * (syl / n_w) - 102 * (len(ss) / n_w)
        name = "Fernández-Huerta"
    else:
        score = 206.835 - 1.015 * (n_w / len(ss)) - 84.6 * (syl / n_w)
        name = "Flesch"
    level = "muy fácil" if score > 80 else "fácil" if score > 65 else "normal" if score > 50 else "difícil" if score > 30 else "muy difícil"
    return {"index": name, "score": round(score, 1), "level": level, "words": n_w, "sentences": len(ss),
            "avg_words_per_sentence": round(n_w / len(ss), 1)}


@tool("normalize_text", "Normaliza texto: minúsculas, sin acentos, sin signos, espacios simples",
      params={**TXT, "lower": {"type": "boolean"}, "accents": {"type": "boolean"}, "punctuation": {"type": "boolean"}},
      tags=T)
def normalize_text(ctx, text=None, path=None, lower=True, accents=False, punctuation=False):
    t = unicodedata.normalize("NFC", load_text(ctx, text, path))
    if lower:
        t = t.lower()
    if not accents:
        t = strip_accents(t)
    if not punctuation:
        t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


@tool("remove_stopwords", "Quita las palabras vacías (artículos, preposiciones…) de un texto",
      params={**TXT, "lang": {"type": "string"}}, tags=T)
def remove_stopwords(ctx, text=None, path=None, lang=None):
    t = load_text(ctx, text, path)
    stop = stopwords_for(t, lang)
    return " ".join(w for w in words(t, lower=False) if w.lower() not in stop)


_PATTERNS = {
    "emails": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "urls": r"https?://[^\s)>\"']+",
    "phones": r"(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9,12}",
    "dates": r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b",
    "numbers": r"[-+]?\d+(?:[.,]\d+)?",
    "hashtags": r"#\w+",
    "mentions": r"@\w+",
    "money": r"\d+(?:[.,]\d+)?\s?(?:€|\$|EUR|USD)|[€$]\s?\d+(?:[.,]\d+)?",
}


@tool("extract_entities", "Extrae entidades con patrones: emails, urls, teléfonos, fechas, números, importes, "
      "hashtags, menciones y nombres propios", params={**TXT, "kinds": {"type": "array"}}, tags=T)
def extract_entities(ctx, text=None, path=None, kinds=None):
    t = load_text(ctx, text, path)
    out = {k: sorted(set(m.strip() for m in re.findall(p, t)))[:200] for k, p in _PATTERNS.items()
           if not kinds or k in kinds}
    if not kinds or "proper_nouns" in kinds:
        caps = re.findall(r"(?<![.!?]\s)(?<!^)\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)*)", t)
        out["proper_nouns"] = sorted(set(caps))[:200]
    return out


@tool("slugify", "Convierte un texto en un identificador para URLs o ficheros",
      params={"text": {"type": "string"}}, required=["text"], tags=T)
def slugify(ctx, text):
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(text.lower())).strip("-")


@tool("chunk_text", "Trocea un texto largo en fragmentos de N tokens (para RAG o para procesarlo por partes)",
      params={**TXT, "max_tokens": {"type": "integer"}, "overlap": {"type": "integer"}}, tags=T)
def chunk_text_tool(ctx, text=None, path=None, max_tokens=500, overlap=40):
    parts = chunk_text(load_text(ctx, text, path), max_tokens, overlap)
    return {"chunks": len(parts), "items": [{"i": i, "tokens": estimate_tokens(p), "text": p} for i, p in enumerate(parts)]}


@tool("count_tokens", "Cuenta los tokens de un texto (exacto con el tokenizador del modelo si está disponible)",
      params=TXT, tags=T)
def count_tokens(ctx, text=None, path=None):
    t = load_text(ctx, text, path)
    try:
        return {"tokens": ctx.llm.count_tokens(t), "exact": True}
    except Exception:  # noqa: BLE001
        return {"tokens": estimate_tokens(t), "exact": False}


@tool("text_stats", "Estadísticas de un texto: caracteres, palabras, frases, vocabulario, idioma y tokens",
      params=TXT, tags=T)
def text_stats(ctx, text=None, path=None):
    t = load_text(ctx, text, path)
    ws = words(t)
    return {"chars": len(t), "words": len(ws), "unique_words": len(set(ws)),
            "lexical_diversity": round(len(set(ws)) / (len(ws) or 1), 3), "sentences": len(sentences(t)),
            "lines": t.count("\n") + 1, "avg_word_len": round(sum(map(len, ws)) / (len(ws) or 1), 2),
            "language": detect_lang(t)[0], "tokens_estimate": estimate_tokens(t),
            "entropy_bits": round(-sum(p * math.log2(p) for p in tf(t).values()), 3)}
