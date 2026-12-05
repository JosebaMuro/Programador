"""Utilidades comunes de la biblioteca de herramientas de IA (solo librería estándar).

Las herramientas aceptan el texto o los datos en línea o desde un fichero del workspace,
así funcionan igual en el escritorio que en Android.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import unicodedata
from pathlib import Path

STOP = {
    "es": set("de la que el en y a los del se las por un para con no una su al lo como más pero sus le ya o este sí "
              "porque esta entre cuando muy sin sobre también me hasta hay donde quien desde todo nos durante todos "
              "uno les ni contra otros ese eso ante ellos e esto mí antes algunos qué unos yo otro otras otra él tanto "
              "esa estos mucho quienes nada muchos cual poco ella estar estas algunas algo nosotros mi mis tú te ti tu "
              "tus ellas nosotras vosotros vosotras os mío mía míos mías tuyo tuya es son fue ser ha han era".split()),
    "en": set("the of and to in a is that for it as was with be by on not he i this are or his from at which but have "
              "an they you were her she there been one all we their has would can more if will so what about up out "
              "them some could into other then these its also two than only do how our my me".split()),
    "fr": set("le la les de des du un une et en est que qui dans pour pas sur au aux ce cette il elle ils nous vous "
              "je tu se ne plus par avec son sa ses mais ou où donc".split()),
    "de": set("der die das und ist nicht ein eine zu den von mit sich des auf für im dem es an auch als wie bei "
              "oder aus er sie wir ihr nach was".split()),
    "it": set("il lo la i gli le di da in con su per tra fra un una e è che non si sono come ma anche del della "
              "dei delle al alla".split()),
    "pt": set("o a os as de do da dos das em no na nos nas um uma e é que não se por para com como mas mais "
              "ao aos sua seu".split()),
}

POS = set("bueno buena excelente genial perfecto feliz encanta encantó gusta mejor fantástico maravilloso rápido "
          "fácil útil correcto bien positivo éxito funciona amor alegre good great excellent awesome perfect happy "
          "love like best fantastic wonderful fast easy useful correct nice success works".split())
NEG = set("malo mala terrible horrible peor odio triste lento difícil inútil error falla fallo roto problema "
          "negativo fracaso molesto bad terrible awful worst hate sad slow hard useless error fails broken problem "
          "negative failure annoying bug".split())
NEGATORS = {"no", "nunca", "jamás", "ni", "not", "never", "no-", "sin"}


def load_text(ctx, text: str | None = None, path: str | None = None) -> str:
    if path:
        return ctx.policy.check_path(path, False).read_text(encoding="utf-8", errors="replace")
    if text is None:
        raise ValueError("indica 'text' o 'path'")
    return str(text)


def load_rows(ctx, path: str | None = None, rows=None, delimiter: str | None = None) -> list[dict]:
    """Filas como diccionarios desde CSV/JSON del workspace o desde ``rows`` (lista o JSON)."""
    if rows is not None:
        data = json.loads(rows) if isinstance(rows, str) else rows
        if isinstance(data, dict):
            data = [data]
        return [dict(r) for r in data]
    if not path:
        raise ValueError("indica 'path' (CSV/JSON del workspace) o 'rows'")
    p = ctx.policy.check_path(path, False)
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    if p.suffix.lower() in (".json", ".jsonl"):
        if p.suffix.lower() == ".jsonl":
            return [json.loads(l) for l in raw.splitlines() if l.strip()]
        data = json.loads(raw)
        return data if isinstance(data, list) else [data]
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    return [dict(r) for r in csv.DictReader(io.StringIO(raw), delimiter=delimiter)]


def to_num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    try:
        return float(str(v).strip().replace(",", ".")) if str(v).strip() != "" else None
    except ValueError:
        return None


def numeric_columns(rows: list[dict]) -> list[str]:
    if not rows:
        return []
    cols = []
    for c in rows[0]:
        vals = [to_num(r.get(c)) for r in rows]
        ok = [v for v in vals if v is not None]
        if ok and len(ok) >= 0.8 * sum(1 for r in rows if str(r.get(c, "")).strip() != ""):
            cols.append(c)
    return cols


def column(rows: list[dict], col: str) -> list[float]:
    if rows and col not in rows[0]:
        raise KeyError(f"no existe la columna '{col}'. Columnas: {list(rows[0])}")
    return [v for v in (to_num(r.get(col)) for r in rows) if v is not None]


def matrix(rows: list[dict], cols: list[str]) -> list[list[float]]:
    out = []
    for r in rows:
        vals = [to_num(r.get(c)) for c in cols]
        if all(v is not None for v in vals):
            out.append(vals)
    return out


def save_rows(ctx, rows: list[dict], out: str) -> str:
    p = ctx.policy.check_path(out, True)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix.lower() == ".json":
        p.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        cols = list(dict.fromkeys(k for r in rows for k in r))
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    return f"{len(rows)} filas guardadas en {out}"


def words(text: str, lower: bool = True) -> list[str]:
    toks = re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", text, re.UNICODE)
    return [t.lower() for t in toks] if lower else toks


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?¡¿…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡\"“(0-9])|\n{2,}", text.strip())
    return [p.strip() for p in parts if p and p.strip()]


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def detect_lang(text: str) -> tuple[str, dict]:
    ws = words(text)
    scores = {lang: sum(1 for w in ws if w in st) for lang, st in STOP.items()}
    best = max(scores, key=scores.get) if ws else "?"
    return (best if scores.get(best) else "?"), scores


def stopwords_for(text: str, lang: str | None = None) -> set[str]:
    lang = lang or detect_lang(text)[0]
    return STOP.get(lang, STOP["es"] | STOP["en"])


def tf(text: str, stop: set[str] | None = None) -> dict[str, float]:
    ws = [w for w in words(text) if not stop or w not in stop]
    out: dict[str, float] = {}
    for w in ws:
        out[w] = out.get(w, 0) + 1
    n = len(ws) or 1
    return {k: v / n for k, v in out.items()}


def tfidf_vectors(docs: list[str], stop: set[str] | None = None) -> tuple[list[dict[str, float]], dict[str, float]]:
    tfs = [tf(d, stop) for d in docs]
    df: dict[str, int] = {}
    for t in tfs:
        for w in t:
            df[w] = df.get(w, 0) + 1
    n = len(docs)
    idf = {w: math.log((1 + n) / (1 + c)) + 1 for w, c in df.items()}
    return [{w: v * idf[w] for w, v in t.items()} for t in tfs], idf


def cos_sparse(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def cos_dense(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def stdev(xs, sample: bool = True):
    xs = list(xs)
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - (1 if sample else 0)))


def quantile(xs, q: float) -> float:
    s = sorted(xs)
    if not s:
        return float("nan")
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def models_dir(ctx) -> Path:
    d = ctx.workspace / ".codeforge" / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_model(ctx, name: str, data: dict) -> str:
    safe = re.sub(r"[^\w.-]", "_", name)[:60] or "modelo"
    p = models_dir(ctx) / f"{safe}.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return safe


def load_model(ctx, name: str) -> dict:
    safe = re.sub(r"[^\w.-]", "_", name)[:60]
    p = models_dir(ctx) / f"{safe}.json"
    if not p.exists():
        raise FileNotFoundError(f"no existe el modelo '{name}'. Modelos: {[x.stem for x in models_dir(ctx).glob('*.json')]}")
    return json.loads(p.read_text(encoding="utf-8"))


def rnd(x, n: int = 4):
    if isinstance(x, float):
        return round(x, n) if math.isfinite(x) else str(x)
    if isinstance(x, list):
        return [rnd(v, n) for v in x]
    if isinstance(x, dict):
        return {k: rnd(v, n) for k, v in x.items()}
    return x
