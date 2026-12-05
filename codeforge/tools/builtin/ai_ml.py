"""Biblioteca IA · aprendizaje automático clásico (14 herramientas, estilo scikit-learn sin dependencias).

Los modelos entrenados se guardan en <workspace>/.codeforge/models/<nombre>.json y se usan con
``model_predict``. Las columnas de texto de las variables X se convierten a one-hot automáticamente.
"""
from __future__ import annotations

import math
import random

from codeforge.tools.aikit import load_model, load_rows, mean, numeric_columns, rnd, save_model, save_rows, stdev, to_num, words
from codeforge.tools.base import ToolResult, tool

T = ["ia", "ml"]
SRC = {"path": {"type": "string", "description": "CSV/JSON del workspace"}, "rows": {"type": "array"}}


# ---------------------------------------------------------------- preparación de datos
def _design(data, features, enc=None):
    """Matriz numérica a partir de columnas (numéricas tal cual; texto → one-hot). ``enc`` reutiliza la codificación."""
    if enc is None:
        enc = {}
        nums = set(numeric_columns(data))
        for f in features:
            if f in nums:
                vals = [to_num(r.get(f)) for r in data if to_num(r.get(f)) is not None]
                enc[f] = {"kind": "num", "mean": mean(vals), "std": stdev(vals) or 1.0}
            else:
                enc[f] = {"kind": "cat", "values": sorted({str(r.get(f, "")) for r in data})}
    X = []
    for r in data:
        row = []
        for f in features:
            e = enc[f]
            if e["kind"] == "num":
                v = to_num(r.get(f))
                row.append(((v if v is not None else e["mean"]) - e["mean"]) / e["std"])
            else:
                row += [1.0 if str(r.get(f, "")) == v else 0.0 for v in e["values"]]
        X.append(row)
    return X, enc


def _xy(ctx, path, rows, target, features):
    data = load_rows(ctx, path, rows)
    if not data:
        raise ValueError("no hay datos")
    features = features or [c for c in data[0] if c != target]
    data = [r for r in data if str(r.get(target, "")).strip() != ""]
    X, enc = _design(data, features)
    y = [str(r[target]) for r in data]
    return X, y, features, enc


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


# ---------------------------------------------------------------- herramientas
@tool("kmeans_cluster", "Agrupa filas en k clústeres (k-means++) y añade la columna 'cluster'",
      params={**SRC, "k": {"type": "integer"}, "features": {"type": "array"}, "out": {"type": "string"}}, tags=T)
def kmeans_cluster(ctx, path=None, rows=None, k=3, features=None, out=None):
    data = load_rows(ctx, path, rows)
    features = features or numeric_columns(data)
    X, _ = _design(data, features)
    rng = random.Random(0)
    cents = [X[rng.randrange(len(X))]]
    while len(cents) < k:
        d2 = [min(_dist(x, c) ** 2 for c in cents) for x in X]
        tot = sum(d2) or 1
        r, acc = rng.random() * tot, 0.0
        for x, d in zip(X, d2):
            acc += d
            if acc >= r:
                cents.append(x)
                break
    for _ in range(100):
        lab = [min(range(k), key=lambda c: _dist(x, cents[c])) for x in X]
        new = []
        for c in range(k):
            mem = [X[i] for i in range(len(X)) if lab[i] == c]
            new.append([sum(v) / len(mem) for v in zip(*mem)] if mem else cents[c])
        if new == cents:
            break
        cents = new
    inertia = sum(_dist(x, cents[l]) ** 2 for x, l in zip(X, lab))
    for r, l in zip(data, lab):
        r["cluster"] = l
    sizes = {c: lab.count(c) for c in range(k)}
    res = {"k": k, "sizes": sizes, "inertia": round(inertia, 4), "features": features}
    if out:
        res["saved"] = save_rows(ctx, data, out)
    else:
        res["rows"] = data[:50]
    return res


@tool("knn_classify", "Clasifica filas nuevas por los k vecinos más cercanos de un conjunto de entrenamiento",
      params={"train": {"type": "string"}, "target": {"type": "string"}, "query_rows": {"type": "array"},
              "k": {"type": "integer"}, "features": {"type": "array"}}, required=["train", "target", "query_rows"], tags=T)
def knn_classify(ctx, train, target, query_rows, k=5, features=None):
    X, y, features, enc = _xy(ctx, train, None, target, features)
    Q, _ = _design(query_rows, features, enc)
    out = []
    for q in Q:
        near = sorted(range(len(X)), key=lambda i: _dist(q, X[i]))[:k]
        votes: dict[str, float] = {}
        for i in near:
            votes[y[i]] = votes.get(y[i], 0) + 1 / (1e-9 + _dist(q, X[i]))
        best = max(votes, key=votes.get)
        out.append({"prediction": best, "confidence": round(votes[best] / sum(votes.values()), 3)})
    return out


@tool("naive_bayes_train", "Entrena un clasificador de textos Naive Bayes (p. ej. spam, temas, intención)",
      params={**SRC, "text_column": {"type": "string"}, "target": {"type": "string"}, "name": {"type": "string"}},
      required=["text_column", "target", "name"], tags=T)
def naive_bayes_train(ctx, text_column, target, name, path=None, rows=None):
    data = load_rows(ctx, path, rows)
    counts: dict[str, dict[str, int]] = {}
    docs: dict[str, int] = {}
    vocab = set()
    for r in data:
        c = str(r.get(target))
        docs[c] = docs.get(c, 0) + 1
        for w in words(str(r.get(text_column, ""))):
            counts.setdefault(c, {})[w] = counts.setdefault(c, {}).get(w, 0) + 1
            vocab.add(w)
    model = {"kind": "naive_bayes", "text_column": text_column, "target": target, "counts": counts, "docs": docs,
             "vocab": len(vocab)}
    return f"Modelo '{save_model(ctx, name, model)}' entrenado: {len(data)} textos, {len(docs)} clases, {len(vocab)} palabras"


def _nb_predict(m, text):
    total = sum(m["docs"].values())
    scores = {}
    for c, n in m["docs"].items():
        wc = m["counts"].get(c, {})
        tot = sum(wc.values())
        s = math.log(n / total)
        for w in words(text):
            s += math.log((wc.get(w, 0) + 1) / (tot + m["vocab"]))
        scores[c] = s
    mx = max(scores.values())
    exp = {c: math.exp(v - mx) for c, v in scores.items()}
    z = sum(exp.values())
    best = max(exp, key=exp.get)
    return {"prediction": best, "probabilities": {c: round(v / z, 4) for c, v in exp.items()}}


def _sigmoid(z):
    return 1 / (1 + math.exp(-max(-60, min(60, z))))


@tool("logistic_regression_train", "Entrena una regresión logística (binaria o multiclase uno-contra-todos)",
      params={**SRC, "target": {"type": "string"}, "name": {"type": "string"}, "features": {"type": "array"},
              "epochs": {"type": "integer"}, "lr": {"type": "number"}}, required=["target", "name"], tags=T)
def logistic_regression_train(ctx, target, name, path=None, rows=None, features=None, epochs=300, lr=0.1):
    X, y, features, enc = _xy(ctx, path, rows, target, features)
    classes = sorted(set(y))
    W = {}
    for c in (classes if len(classes) > 2 else classes[1:]):
        w = [0.0] * (len(X[0]) + 1)
        t = [1.0 if v == c else 0.0 for v in y]
        for _ in range(epochs):
            grad = [0.0] * len(w)
            for x, tt in zip(X, t):
                err = _sigmoid(w[0] + sum(a * b for a, b in zip(w[1:], x))) - tt
                grad[0] += err
                for j, xv in enumerate(x):
                    grad[j + 1] += err * xv
            w = [wi - lr * g / len(X) - (lr * 1e-3 * wi if i else 0) for i, (wi, g) in enumerate(zip(w, grad))]
        W[c] = w
    model = {"kind": "logistic", "target": target, "features": features, "enc": enc, "classes": classes, "W": W}
    acc = mean(1.0 if _predict(model, r)["prediction"] == yy else 0.0 for r, yy in zip(load_rows(ctx, path, rows), y))
    return f"Modelo '{save_model(ctx, name, model)}' entrenado (precisión en entrenamiento {acc:.1%})"


def _tree(X, y, depth, max_depth, min_leaf):
    classes = {c: y.count(c) for c in set(y)}
    leaf = {"leaf": max(classes, key=classes.get), "dist": classes}
    if depth >= max_depth or len(set(y)) == 1 or len(y) < 2 * min_leaf:
        return leaf

    def gini(lbls):
        n = len(lbls)
        return 1 - sum((lbls.count(c) / n) ** 2 for c in set(lbls)) if n else 0
    best = None
    for j in range(len(X[0])):
        vals = sorted(set(x[j] for x in X))
        for a, b in zip(vals, vals[1:]):
            thr = (a + b) / 2
            L = [yy for x, yy in zip(X, y) if x[j] <= thr]
            R = [yy for x, yy in zip(X, y) if x[j] > thr]
            if len(L) < min_leaf or len(R) < min_leaf:
                continue
            g = (len(L) * gini(L) + len(R) * gini(R)) / len(y)
            if best is None or g < best[0]:
                best = (g, j, thr)
    if best is None or best[0] >= gini(y):
        return leaf
    _, j, thr = best
    li = [i for i, x in enumerate(X) if x[j] <= thr]
    ri = [i for i, x in enumerate(X) if x[j] > thr]
    return {"f": j, "t": thr, "l": _tree([X[i] for i in li], [y[i] for i in li], depth + 1, max_depth, min_leaf),
            "r": _tree([X[i] for i in ri], [y[i] for i in ri], depth + 1, max_depth, min_leaf)}


@tool("decision_tree_train", "Entrena un árbol de decisión (CART, Gini) interpretable",
      params={**SRC, "target": {"type": "string"}, "name": {"type": "string"}, "features": {"type": "array"},
              "max_depth": {"type": "integer"}, "min_leaf": {"type": "integer"}}, required=["target", "name"], tags=T)
def decision_tree_train(ctx, target, name, path=None, rows=None, features=None, max_depth=5, min_leaf=2):
    X, y, features, enc = _xy(ctx, path, rows, target, features)
    model = {"kind": "tree", "target": target, "features": features, "enc": enc,
             "tree": _tree(X, y, 0, max_depth, min_leaf)}
    acc = mean(1.0 if _walk(model["tree"], x)["leaf"] == yy else 0.0 for x, yy in zip(X, y))
    return f"Árbol '{save_model(ctx, name, model)}' entrenado (precisión en entrenamiento {acc:.1%})"


def _walk(node, x):
    while "leaf" not in node:
        node = node["l"] if x[node["f"]] <= node["t"] else node["r"]
    return node


@tool("mlp_train", "Entrena una red neuronal pequeña (MLP, una capa oculta, retropropagación) para clasificar",
      params={**SRC, "target": {"type": "string"}, "name": {"type": "string"}, "features": {"type": "array"},
              "hidden": {"type": "integer"}, "epochs": {"type": "integer"}, "lr": {"type": "number"}},
      required=["target", "name"], tags=T)
def mlp_train(ctx, target, name, path=None, rows=None, features=None, hidden=16, epochs=200, lr=0.05):
    X, y, features, enc = _xy(ctx, path, rows, target, features)
    classes = sorted(set(y))
    rng = random.Random(1)
    nin, nout = len(X[0]), len(classes)
    W1 = [[rng.gauss(0, 1 / math.sqrt(nin)) for _ in range(nin)] for _ in range(hidden)]
    b1 = [0.0] * hidden
    W2 = [[rng.gauss(0, 1 / math.sqrt(hidden)) for _ in range(hidden)] for _ in range(nout)]
    b2 = [0.0] * nout
    idx = list(range(len(X)))
    for _ in range(epochs):
        rng.shuffle(idx)
        for i in idx:
            x = X[i]
            h = [math.tanh(b + sum(w * v for w, v in zip(row, x))) for row, b in zip(W1, b1)]
            z = [b + sum(w * v for w, v in zip(row, h)) for row, b in zip(W2, b2)]
            mz = max(z)
            e = [math.exp(v - mz) for v in z]
            p = [v / sum(e) for v in e]
            dz = [pk - (1.0 if classes[k] == y[i] else 0.0) for k, pk in enumerate(p)]
            dh = [(1 - h[j] ** 2) * sum(dz[k] * W2[k][j] for k in range(nout)) for j in range(hidden)]
            for k in range(nout):
                W2[k] = [w - lr * dz[k] * hv for w, hv in zip(W2[k], h)]
                b2[k] -= lr * dz[k]
            for j in range(hidden):
                W1[j] = [w - lr * dh[j] * xv for w, xv in zip(W1[j], x)]
                b1[j] -= lr * dh[j]
    model = {"kind": "mlp", "target": target, "features": features, "enc": enc, "classes": classes,
             "W1": W1, "b1": b1, "W2": W2, "b2": b2}
    acc = mean(1.0 if _mlp(model, x)[0] == yy else 0.0 for x, yy in zip(X, y))
    return f"Red '{save_model(ctx, name, model)}' entrenada (precisión en entrenamiento {acc:.1%})"


def _mlp(m, x):
    h = [math.tanh(b + sum(w * v for w, v in zip(row, x))) for row, b in zip(m["W1"], m["b1"])]
    z = [b + sum(w * v for w, v in zip(row, h)) for row, b in zip(m["W2"], m["b2"])]
    mz = max(z)
    e = [math.exp(v - mz) for v in z]
    p = [v / sum(e) for v in e]
    k = max(range(len(p)), key=lambda i: p[i])
    return m["classes"][k], dict(zip(m["classes"], (round(v, 4) for v in p)))


def _predict(m, row):
    if m["kind"] == "naive_bayes":
        return _nb_predict(m, str(row.get(m["text_column"], "")))
    x = _design([row], m["features"], m["enc"])[0][0]
    if m["kind"] == "tree":
        leaf = _walk(m["tree"], x)
        tot = sum(leaf["dist"].values())
        return {"prediction": leaf["leaf"], "probabilities": {c: round(n / tot, 4) for c, n in leaf["dist"].items()}}
    if m["kind"] == "mlp":
        c, p = _mlp(m, x)
        return {"prediction": c, "probabilities": p}
    if m["kind"] == "logistic":
        probs = {c: _sigmoid(w[0] + sum(a * b for a, b in zip(w[1:], x))) for c, w in m["W"].items()}
        if len(m["classes"]) == 2:
            p1 = probs[m["classes"][1]]
            probs = {m["classes"][0]: 1 - p1, m["classes"][1]: p1}
        best = max(probs, key=probs.get)
        return {"prediction": best, "probabilities": {c: round(v, 4) for c, v in probs.items()}}
    raise ValueError(f"tipo de modelo desconocido: {m['kind']}")


@tool("model_predict", "Predice con un modelo guardado (naive_bayes, logístico, árbol o red) sobre filas nuevas",
      params={"name": {"type": "string"}, "rows": {"type": "array"}, "path": {"type": "string"}},
      required=["name"], tags=T)
def model_predict(ctx, name, rows=None, path=None):
    m = load_model(ctx, name)
    return [_predict(m, r) for r in load_rows(ctx, path, rows)][:500]


@tool("confusion_matrix", "Matriz de confusión entre etiquetas reales y predichas",
      params={"y_true": {"type": "array"}, "y_pred": {"type": "array"}}, required=["y_true", "y_pred"], tags=T)
def confusion_matrix(ctx, y_true, y_pred):
    labels = sorted({str(v) for v in list(y_true) + list(y_pred)})
    m = {a: {b: 0 for b in labels} for a in labels}
    for a, b in zip(y_true, y_pred):
        m[str(a)][str(b)] += 1
    return {"labels": labels, "matrix": m}


@tool("classification_metrics", "Exactitud, precisión, exhaustividad y F1 (por clase y macro)",
      params={"y_true": {"type": "array"}, "y_pred": {"type": "array"}}, required=["y_true", "y_pred"], tags=T)
def classification_metrics(ctx, y_true, y_pred):
    yt, yp = [str(v) for v in y_true], [str(v) for v in y_pred]
    labels = sorted(set(yt) | set(yp))
    per = {}
    for c in labels:
        tp = sum(1 for a, b in zip(yt, yp) if a == c and b == c)
        fp = sum(1 for a, b in zip(yt, yp) if a != c and b == c)
        fn = sum(1 for a, b in zip(yt, yp) if a == c and b != c)
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        per[c] = {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0, "support": yt.count(c)}
    return rnd({"accuracy": sum(a == b for a, b in zip(yt, yp)) / (len(yt) or 1), "per_class": per,
                "macro_f1": mean(v["f1"] for v in per.values())})


@tool("regression_metrics", "Métricas de regresión: MAE, MSE, RMSE, R² y MAPE",
      params={"y_true": {"type": "array"}, "y_pred": {"type": "array"}}, required=["y_true", "y_pred"], tags=T)
def regression_metrics(ctx, y_true, y_pred):
    a, b = [float(v) for v in y_true], [float(v) for v in y_pred]
    err = [x - y for x, y in zip(a, b)]
    mse = mean(e * e for e in err)
    ma = mean(a)
    ss = sum((x - ma) ** 2 for x in a) or 1
    return rnd({"mae": mean(abs(e) for e in err), "mse": mse, "rmse": math.sqrt(mse),
                "r2": 1 - sum(e * e for e in err) / ss,
                "mape_%": 100 * mean(abs(e / x) for e, x in zip(err, a) if x)})


@tool("pca", "Análisis de componentes principales: varianza explicada y proyección en n componentes",
      params={**SRC, "n_components": {"type": "integer"}, "features": {"type": "array"}}, tags=T)
def pca(ctx, path=None, rows=None, n_components=2, features=None):
    data = load_rows(ctx, path, rows)
    features = features or numeric_columns(data)
    X, _ = _design(data, features)
    d = len(X[0])
    C = [[sum(x[i] * x[j] for x in X) / (len(X) - 1) for j in range(d)] for i in range(d)]
    total = sum(C[i][i] for i in range(d)) or 1
    comps, vals = [], []
    rng = random.Random(0)
    for _ in range(min(n_components, d)):
        v = [rng.random() for _ in range(d)]
        for _ in range(300):  # iteración de potencia con deflación
            w = [sum(C[i][j] * v[j] for j in range(d)) for i in range(d)]
            n = math.sqrt(sum(x * x for x in w)) or 1
            v = [x / n for x in w]
        lam = sum(v[i] * sum(C[i][j] * v[j] for j in range(d)) for i in range(d))
        comps.append(v)
        vals.append(lam)
        C = [[C[i][j] - lam * v[i] * v[j] for j in range(d)] for i in range(d)]
    proj = [[sum(a * b for a, b in zip(x, c)) for c in comps] for x in X]
    return rnd({"explained_variance_ratio": [v / total for v in vals], "components": comps,
                "features": features, "projection_head": proj[:20]})


@tool("cross_validate", "Validación cruzada k-fold de un clasificador (tree, knn o naive_bayes)",
      params={"path": {"type": "string"}, "target": {"type": "string"}, "model": {"type": "string"},
              "folds": {"type": "integer"}, "text_column": {"type": "string"}},
      required=["path", "target"], tags=T)
def cross_validate(ctx, path, target, model="tree", folds=5, text_column=None):
    data = [r for r in load_rows(ctx, path) if str(r.get(target, "")).strip()]
    random.Random(7).shuffle(data)
    accs = []
    for f in range(folds):
        test = data[f::folds]
        train = [r for i, r in enumerate(data) if i % folds != f]
        if model == "naive_bayes":
            naive_bayes_train(ctx, text_column, target, "_cv", rows=train)
            m = load_model(ctx, "_cv")
            pred = [_nb_predict(m, str(r.get(text_column, "")))["prediction"] for r in test]
        else:
            feats = [c for c in data[0] if c != target]
            X, _, _, enc = _xy(ctx, None, train, target, feats)
            ytr = [str(r[target]) for r in train]
            Q, _ = _design(test, feats, enc)
            if model == "knn":
                pred = [max(set(n := [ytr[i] for i in sorted(range(len(X)), key=lambda i: _dist(q, X[i]))[:5]]),
                            key=n.count) for q in Q]
            else:
                t = _tree(X, ytr, 0, 5, 2)
                pred = [_walk(t, q)["leaf"] for q in Q]
        accs.append(mean(1.0 if p == str(r[target]) else 0.0 for p, r in zip(pred, test)))
    return rnd({"model": model, "folds": folds, "accuracy_per_fold": accs, "mean_accuracy": mean(accs),
                "std": stdev(accs)})


@tool("one_hot_encode", "Codifica columnas de texto en columnas binarias (one-hot)",
      params={**SRC, "columns": {"type": "array"}, "out": {"type": "string"}}, required=["columns"], tags=T)
def one_hot_encode(ctx, columns, path=None, rows=None, out=None):
    columns = [columns] if isinstance(columns, str) else columns
    data = load_rows(ctx, path, rows)
    for c in columns:
        vals = sorted({str(r.get(c, "")) for r in data})
        if len(vals) > 200:
            return ToolResult(False, error=f"'{c}' tiene {len(vals)} valores distintos (demasiados para one-hot)")
        for r in data:
            v = str(r.pop(c, ""))
            for u in vals:
                r[f"{c}={u}"] = 1 if v == u else 0
    return save_rows(ctx, data, out) if out else {"rows": len(data), "data": data[:20]}


@tool("list_models", "Lista los modelos entrenados guardados (tipo, variable objetivo, tamaño) o borra uno",
      params={"delete": {"type": "string", "description": "nombre de un modelo a borrar"}}, tags=T)
def list_models(ctx, delete=None):
    from codeforge.tools.aikit import models_dir

    d = models_dir(ctx)
    if delete:
        p = d / f"{delete}.json"
        if not p.exists():
            return ToolResult(False, error=f"no existe el modelo '{delete}'")
        p.unlink()
        return f"Modelo '{delete}' borrado"
    out = []
    for p in sorted(d.glob("*.json")):
        try:
            m = load_model(ctx, p.stem)
        except Exception:  # noqa: BLE001
            continue
        out.append({"name": p.stem, "kind": m.get("kind"), "target": m.get("target"),
                    "features": m.get("features"), "kb": round(p.stat().st_size / 1024, 1)})
    return out or "No hay modelos guardados"
