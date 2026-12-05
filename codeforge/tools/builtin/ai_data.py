"""Biblioteca IA · datos tabulares y JSON (16 herramientas, estilo pandas sin dependencias)."""
from __future__ import annotations

import json
import random
import re

from codeforge.tools.aikit import (column, load_rows, mean, numeric_columns, quantile, rnd, save_rows, stdev,
                                   to_num)
from codeforge.tools.base import tool

T = ["ia", "datos"]
SRC = {"path": {"type": "string", "description": "CSV/JSON del workspace"},
       "rows": {"type": "array", "description": "filas en línea (lista de objetos)"}}
OUT = {"out": {"type": "string", "description": "fichero de salida (opcional)"}}


def _ret(ctx, rows, out, limit=50):
    if out:
        return save_rows(ctx, rows, out)
    return {"rows": len(rows), "data": rows[:limit]}


@tool("data_preview", "Vista previa de un CSV/JSON: columnas, tipos, nº de filas y primeras filas",
      params={**SRC, "n": {"type": "integer"}}, tags=T)
def data_preview(ctx, path=None, rows=None, n=5):
    data = load_rows(ctx, path, rows)
    nums = set(numeric_columns(data))
    cols = list(data[0]) if data else []
    return {"rows": len(data), "columns": {c: "número" if c in nums else "texto" for c in cols}, "head": data[:n]}


@tool("data_describe", "Estadística descriptiva por columna (media, desviación, mín, cuartiles, máx, nulos, únicos)",
      params=SRC, tags=T)
def data_describe(ctx, path=None, rows=None):
    data = load_rows(ctx, path, rows)
    out = {}
    nums = numeric_columns(data)
    for c in (list(data[0]) if data else []):
        nulls = sum(1 for r in data if str(r.get(c, "")).strip() == "")
        if c in nums:
            xs = column(data, c)
            out[c] = rnd({"count": len(xs), "mean": mean(xs), "std": stdev(xs), "min": min(xs), "q1": quantile(xs, .25),
                          "median": quantile(xs, .5), "q3": quantile(xs, .75), "max": max(xs), "nulls": nulls})
        else:
            vals = [str(r.get(c, "")) for r in data]
            freq: dict[str, int] = {}
            for v in vals:
                freq[v] = freq.get(v, 0) + 1
            top = max(freq.items(), key=lambda x: x[1]) if freq else ("", 0)
            out[c] = {"count": len(vals), "unique": len(freq), "top": top[0], "top_freq": top[1], "nulls": nulls}
    return out


_OPS = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
        "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
        "contains": lambda a, b: str(b).lower() in str(a).lower(),
        "regex": lambda a, b: re.search(str(b), str(a)) is not None}


@tool("data_filter", "Filtra filas por condiciones [[columna, op, valor], …] con op ==,!=,>,>=,<,<=,contains,regex",
      params={**SRC, **OUT, "where": {"type": ["array", "string"], "description": "[[col, op, valor]] o 'x > 2 and cat == a'"}}, required=["where"], tags=T)
def data_filter(ctx, where, path=None, rows=None, out=None):
    data = load_rows(ctx, path, rows)
    if isinstance(where, str):  # también "x > 2 and cat == a"
        where = [list(m.groups()) for part in re.split(r"\s+(?:and|y)\s+|;", where)
                 if (m := re.match(r"\s*(.+?)\s*(==|!=|>=|<=|>|<|=|contains|regex)\s*(.+?)\s*$", part))]
    elif where and not isinstance(where[0], (list, tuple)):
        where = [where]
    where = [(c, "==" if op == "=" else op, str(v).strip("'\"")) for c, op, v in where]

    def ok(r):
        for c, op, v in where:
            a, b = r.get(c), v
            if op in (">", ">=", "<", "<=") or (to_num(a) is not None and to_num(b) is not None and op in ("==", "!=")):
                a, b = to_num(a), to_num(b)
                if a is None or b is None:
                    return False
            if not _OPS[op](a, b):
                return False
        return True
    return _ret(ctx, [r for r in data if ok(r)], out)


@tool("data_sort", "Ordena filas por una o varias columnas",
      params={**SRC, **OUT, "by": {"type": "array"}, "descending": {"type": "boolean"}}, required=["by"], tags=T)
def data_sort(ctx, by, path=None, rows=None, out=None, descending=False):
    by = [by] if isinstance(by, str) else by
    data = load_rows(ctx, path, rows)

    def key(r):
        return tuple((0, to_num(r.get(c))) if to_num(r.get(c)) is not None else (1, str(r.get(c, ""))) for c in by)
    return _ret(ctx, sorted(data, key=key, reverse=descending), out)


_AGG = {"sum": sum, "mean": mean, "min": min, "max": max, "count": len, "median": lambda xs: quantile(xs, .5),
        "std": stdev}


@tool("data_groupby", "Agrupa por columnas y agrega (sum, mean, min, max, count, median, std)",
      params={**SRC, **OUT, "by": {"type": "array"}, "agg": {"type": "object", "description": "{columna: función}"}},
      required=["by", "agg"], tags=T)
def data_groupby(ctx, by, agg, path=None, rows=None, out=None):
    by = [by] if isinstance(by, str) else by
    data = load_rows(ctx, path, rows)
    groups: dict[tuple, list] = {}
    for r in data:
        groups.setdefault(tuple(r.get(c) for c in by), []).append(r)
    res = []
    for k, rs in groups.items():
        row = dict(zip(by, k))
        for col, fn in agg.items():
            xs = [v for v in (to_num(r.get(col)) for r in rs) if v is not None] if fn != "count" else rs
            row[f"{col}_{fn}"] = rnd(_AGG[fn](xs)) if xs else None
        res.append(row)
    return _ret(ctx, res, out)


@tool("data_pivot", "Tabla dinámica: filas × columnas con un valor agregado",
      params={**SRC, **OUT, "index": {"type": "string"}, "columns": {"type": "string"}, "values": {"type": "string"},
              "agg": {"type": "string"}}, required=["index", "columns", "values"], tags=T)
def data_pivot(ctx, index, columns, values, path=None, rows=None, out=None, agg="sum"):
    data = load_rows(ctx, path, rows)
    cells: dict[tuple, list] = {}
    cols = []
    for r in data:
        c = str(r.get(columns))
        if c not in cols:
            cols.append(c)
        v = to_num(r.get(values))
        if v is not None:
            cells.setdefault((str(r.get(index)), c), []).append(v)
    res = []
    for i in dict.fromkeys(str(r.get(index)) for r in data):
        row = {index: i}
        for c in cols:
            xs = cells.get((i, c), [])
            row[c] = rnd(_AGG[agg](xs)) if xs else None
        res.append(row)
    return _ret(ctx, res, out)


@tool("data_join", "Une dos tablas por una columna clave (inner o left)",
      params={"left": {"type": "string"}, "right": {"type": "string"}, "on": {"type": "string"},
              "how": {"type": "string"}, **OUT}, required=["left", "right", "on"], tags=T)
def data_join(ctx, left, right, on, how="inner", out=None):
    a, b = load_rows(ctx, left), load_rows(ctx, right)
    idx: dict = {}
    for r in b:
        idx.setdefault(r.get(on), []).append(r)
    res = []
    for r in a:
        matches = idx.get(r.get(on))
        if matches:
            res += [{**r, **{k: v for k, v in m.items() if k != on}} for m in matches]
        elif how == "left":
            res.append(dict(r))
    return _ret(ctx, res, out)


@tool("data_convert", "Convierte entre CSV, JSON y JSONL (según la extensión de salida)",
      params={"path": {"type": "string"}, "out": {"type": "string"}}, required=["path", "out"], tags=T)
def data_convert(ctx, path, out):
    data = load_rows(ctx, path)
    if out.endswith(".jsonl"):
        p = ctx.policy.check_path(out, True)
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in data) + "\n", encoding="utf-8")
        return f"{len(data)} filas en {out}"
    return save_rows(ctx, data, out)


@tool("json_query", "Extrae valores de un JSON con una ruta (a.b[0].c, * para todos los elementos)",
      params={"path": {"type": "string"}, "json_text": {"type": "string"}, "query": {"type": "string"}},
      required=["query"], tags=T)
def json_query(ctx, query, path=None, json_text=None):
    if path:
        data = json.loads(ctx.policy.check_path(path, False).read_text(encoding="utf-8"))
    else:
        data = json.loads(json_text) if isinstance(json_text, str) else json_text
    cur = [data]
    for part in re.findall(r"[^.\[\]]+|\[\d+\]|\[\*\]", query):
        nxt = []
        for c in cur:
            if part == "[*]" or part == "*":
                nxt += list(c.values()) if isinstance(c, dict) else list(c) if isinstance(c, list) else []
            elif part.startswith("[") or (part.lstrip("-").isdigit() and isinstance(c, list)):
                i = int(part.strip("[]"))
                if isinstance(c, list) and -len(c) <= i < len(c):
                    nxt.append(c[i])
            elif isinstance(c, dict) and part in c:
                nxt.append(c[part])
            elif isinstance(c, list):
                nxt += [x[part] for x in c if isinstance(x, dict) and part in x]
        cur = nxt
    return cur[0] if len(cur) == 1 else cur


@tool("json_validate", "Valida un JSON contra un esquema sencillo (type, required, properties, items, enum)",
      params={"data": {"type": "string", "description": "JSON"}, "schema": {"type": "object"}},
      required=["data", "schema"], tags=T)
def json_validate(ctx, data, schema):
    errors = []
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool,
             "null": type(None)}

    def check(v, s, where):
        t = s.get("type")
        if t and not isinstance(v, types.get(t, object)):
            errors.append(f"{where}: se esperaba {t}")
            return
        if "enum" in s and v not in s["enum"]:
            errors.append(f"{where}: {v!r} no está en {s['enum']}")
        if isinstance(v, dict):
            for r in s.get("required", []):
                if r not in v:
                    errors.append(f"{where}: falta '{r}'")
            for k, sub in s.get("properties", {}).items():
                if k in v:
                    check(v[k], sub, f"{where}.{k}")
        if isinstance(v, list) and "items" in s:
            for i, x in enumerate(v):
                check(x, s["items"], f"{where}[{i}]")
    check(json.loads(data) if isinstance(data, str) else data, schema, "$")
    return {"valid": not errors, "errors": errors[:50]}


@tool("json_flatten", "Aplana un JSON anidado a claves con puntos (útil para pasarlo a CSV)",
      params={"data": {"type": "string", "description": "JSON"}}, required=["data"], tags=T)
def json_flatten(ctx, data):
    out = {}

    def walk(v, pre):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{pre}.{k}" if pre else k)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{pre}[{i}]")
        else:
            out[pre] = v
    walk(json.loads(data) if isinstance(data, str) else data, "")
    return out


@tool("detect_outliers", "Valores atípicos de una columna (método IQR o z-score)",
      params={**SRC, "column": {"type": "string"}, "method": {"type": "string"}}, required=["column"], tags=T)
def detect_outliers(ctx, column, path=None, rows=None, method="iqr"):
    data = load_rows(ctx, path, rows)
    xs = [(i, to_num(r.get(column))) for i, r in enumerate(data)]
    xs = [(i, v) for i, v in xs if v is not None]
    vals = [v for _, v in xs]
    if method == "zscore":
        m, s = mean(vals), stdev(vals) or 1
        bad = [(i, v) for i, v in xs if abs((v - m) / s) > 3]
        bounds = [m - 3 * s, m + 3 * s]
    else:
        q1, q3 = quantile(vals, .25), quantile(vals, .75)
        lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
        bad = [(i, v) for i, v in xs if v < lo or v > hi]
        bounds = [lo, hi]
    return rnd({"bounds": bounds, "outliers": [{"row": i, "value": v} for i, v in bad][:200], "count": len(bad)})


@tool("correlation_matrix", "Correlación de Pearson entre las columnas numéricas",
      params=SRC, tags=T)
def correlation_matrix(ctx, path=None, rows=None):
    data = load_rows(ctx, path, rows)
    cols = numeric_columns(data)
    pairs = [[to_num(r.get(c)) for c in cols] for r in data]
    pairs = [p for p in pairs if None not in p]

    def corr(i, j):
        a, b = [p[i] for p in pairs], [p[j] for p in pairs]
        ma, mb = mean(a), mean(b)
        num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
        den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
        return num / den if den else 0.0
    return {c: {d: round(corr(i, j), 3) for j, d in enumerate(cols)} for i, c in enumerate(cols)}


@tool("normalize_columns", "Escala columnas numéricas (minmax 0-1 o zscore)",
      params={**SRC, **OUT, "columns": {"type": "array"}, "method": {"type": "string"}}, tags=T)
def normalize_columns(ctx, path=None, rows=None, out=None, columns=None, method="minmax"):
    data = load_rows(ctx, path, rows)
    for c in columns or numeric_columns(data):
        xs = column(data, c)
        lo, hi, m, s = min(xs), max(xs), mean(xs), stdev(xs) or 1
        for r in data:
            v = to_num(r.get(c))
            if v is not None:
                r[c] = round((v - lo) / ((hi - lo) or 1) if method == "minmax" else (v - m) / s, 6)
    return _ret(ctx, data, out)


@tool("train_test_split", "Divide un conjunto de datos en entrenamiento y prueba (aleatorio, reproducible)",
      params={"path": {"type": "string"}, "test_size": {"type": "number"}, "seed": {"type": "integer"},
              "train_out": {"type": "string"}, "test_out": {"type": "string"}},
      required=["path", "train_out", "test_out"], tags=T)
def train_test_split(ctx, path, train_out, test_out, test_size=0.2, seed=42):
    data = load_rows(ctx, path)
    random.Random(seed).shuffle(data)
    k = int(len(data) * test_size)
    save_rows(ctx, data[k:], train_out)
    save_rows(ctx, data[:k], test_out)
    return {"train": len(data) - k, "test": k}


@tool("data_sample", "Muestra aleatoria de filas (o estratificada por una columna)",
      params={**SRC, **OUT, "n": {"type": "integer"}, "stratify": {"type": "string"}, "seed": {"type": "integer"}},
      tags=T)
def data_sample(ctx, path=None, rows=None, out=None, n=10, stratify=None, seed=0):
    data = load_rows(ctx, path, rows)
    rng = random.Random(seed)
    if not stratify:
        return _ret(ctx, rng.sample(data, min(n, len(data))), out)
    groups: dict = {}
    for r in data:
        groups.setdefault(r.get(stratify), []).append(r)
    res = []
    for g in groups.values():
        res += rng.sample(g, min(len(g), max(1, round(n * len(g) / len(data)))))
    return _ret(ctx, res[:max(n, len(groups))], out)
