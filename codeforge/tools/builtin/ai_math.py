"""Biblioteca IA · matemáticas y estadística (12 herramientas, sin numpy/scipy)."""
from __future__ import annotations

import ast
import math
import operator

from codeforge.tools.aikit import column as col_values, load_rows, mean, quantile, rnd, stdev
from codeforge.tools.base import ToolResult, tool

T = ["ia", "matemáticas"]

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FN = {k: getattr(math, k) for k in ("sqrt", "exp", "log", "log10", "log2", "sin", "cos", "tan", "asin", "acos",
                                     "atan", "sinh", "cosh", "tanh", "floor", "ceil", "factorial", "gamma", "erf",
                                     "degrees", "radians", "comb", "perm", "gcd", "hypot")}
_FN.update(abs=abs, round=round, min=min, max=max, sum=sum, pow=pow)
_CONST = {"pi": math.pi, "e": math.e, "tau": math.tau, "inf": math.inf}


def safe_eval(expr: str, names: dict | None = None):
    names = {**_CONST, **(names or {})}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 1000:
                raise ValueError("exponente demasiado grande")
            return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
            return _UN[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Name) and n.id in names:
            return names[n.id]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FN:
            return _FN[n.func.id](*[ev(a) for a in n.args])
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(x) for x in n.elts]
        raise ValueError(f"expresión no permitida: {ast.dump(n)[:80]}")
    return ev(ast.parse(expr.replace("^", "**"), mode="eval"))


@tool("calculate", "Calculadora segura: expresiones con + - * / ** %, sqrt, log, sin, pi, factorial…",
      params={"expression": {"type": "string"}, "variables": {"type": "object"}}, required=["expression"], tags=T)
def calculate(ctx, expression, variables=None):
    return safe_eval(expression, variables)


@tool("stats_summary", "Estadística de una lista de números (media, mediana, moda, desviación, cuartiles, asimetría)",
      params={"values": {"type": "array"}}, required=["values"], tags=T)
def stats_summary(ctx, values):
    xs = [float(v) for v in values]
    m, s = mean(xs), stdev(xs)
    freq: dict[float, int] = {}
    for x in xs:
        freq[x] = freq.get(x, 0) + 1
    skew = (sum((x - m) ** 3 for x in xs) / len(xs)) / (s ** 3) if s else 0.0
    return rnd({"n": len(xs), "mean": m, "median": quantile(xs, .5), "mode": max(freq, key=freq.get),
                "std": s, "var": s * s, "min": min(xs), "q1": quantile(xs, .25), "q3": quantile(xs, .75),
                "max": max(xs), "skewness": skew})


def _lstsq(X: list[list[float]], y: list[float]) -> list[float]:
    """Mínimos cuadrados por ecuaciones normales (X ya incluye la columna de 1)."""
    Xt = list(zip(*X))
    A = [[sum(a * b for a, b in zip(r, c)) for c in Xt] for r in Xt]
    bvec = [sum(a * b for a, b in zip(r, y)) for r in Xt]
    return _solve(A, bvec)


def _solve(A: list[list[float]], b: list[float]) -> list[float]:
    n = len(A)
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            raise ValueError("sistema singular (sin solución única)")
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


@tool("linear_regression", "Regresión lineal (una o varias variables) con coeficientes y R²",
      params={"path": {"type": "string"}, "rows": {"type": "array"}, "x": {"type": "array", "description": "columnas X"},
              "y": {"type": "string"}}, required=["x", "y"], tags=T)
def linear_regression(ctx, x, y, path=None, rows=None):
    data = load_rows(ctx, path, rows)
    pts = []
    from codeforge.tools.aikit import to_num
    for r in data:
        vals = [to_num(r.get(c)) for c in x] + [to_num(r.get(y))]
        if None not in vals:
            pts.append(vals)
    X = [[1.0] + p[:-1] for p in pts]
    Y = [p[-1] for p in pts]
    coef = _lstsq(X, Y)
    pred = [sum(c * v for c, v in zip(coef, row)) for row in X]
    my = mean(Y)
    ss_res = sum((a - b) ** 2 for a, b in zip(Y, pred))
    ss_tot = sum((a - my) ** 2 for a in Y) or 1
    return rnd({"intercept": coef[0], "coefficients": dict(zip(x, coef[1:])), "r2": 1 - ss_res / ss_tot,
                "rmse": math.sqrt(ss_res / len(Y)), "n": len(Y)})


@tool("polynomial_fit", "Ajusta un polinomio de grado n a puntos (x, y)",
      params={"x": {"type": "array"}, "y": {"type": "array"}, "degree": {"type": "integer"}},
      required=["x", "y"], tags=T)
def polynomial_fit(ctx, x, y, degree=2):
    X = [[float(v) ** k for k in range(degree + 1)] for v in x]
    coef = _lstsq(X, [float(v) for v in y])
    return rnd({"coefficients_low_to_high": coef,
                "formula": " + ".join(f"{c:.4g}·x^{k}" for k, c in enumerate(coef))})


@tool("matrix_ops", "Operaciones con matrices: multiply, transpose, determinant, inverse, add",
      params={"op": {"type": "string"}, "a": {"type": "array"}, "b": {"type": "array"}}, required=["op", "a"], tags=T)
def matrix_ops(ctx, op, a, b=None):
    A = [[float(v) for v in r] for r in a]
    if op == "transpose":
        return [list(r) for r in zip(*A)]
    if op == "add":
        return [[x + y for x, y in zip(r, s)] for r, s in zip(A, b)]
    if op == "multiply":
        B = [[float(v) for v in r] for r in b]
        return rnd([[sum(x * y for x, y in zip(r, c)) for c in zip(*B)] for r in A])
    if op == "determinant":
        n, M, det = len(A), [r[:] for r in A], 1.0
        for c in range(n):
            p = max(range(c, n), key=lambda r: abs(M[r][c]))
            if abs(M[p][c]) < 1e-12:
                return 0.0
            if p != c:
                M[c], M[p] = M[p], M[c]
                det = -det
            det *= M[c][c]
            for r in range(c + 1, n):
                f = M[r][c] / M[c][c]
                M[r] = [x - f * y for x, y in zip(M[r], M[c])]
        return rnd(det)
    if op == "inverse":
        n = len(A)
        cols = [_solve(A, [1.0 if i == j else 0.0 for i in range(n)]) for j in range(n)]
        return rnd([list(r) for r in zip(*cols)])
    return ToolResult(False, error="op: multiply|transpose|determinant|inverse|add")


@tool("solve_linear_system", "Resuelve un sistema de ecuaciones lineales A·x = b",
      params={"a": {"type": "array"}, "b": {"type": "array"}}, required=["a", "b"], tags=T)
def solve_linear_system(ctx, a, b):
    return rnd(_solve(a, b))


def _t_cdf(t: float, df: float) -> float:
    """CDF de la t de Student mediante la beta incompleta regularizada (fracción continua)."""
    x = df / (df + t * t)

    def betacf(a, b, x):
        tiny = 1e-30
        qab, qap, qam = a + b, a + 1, a - 1
        c, d = 1.0, 1 - qab * x / qap
        d = 1 / (d if abs(d) > tiny else tiny)
        h = d
        for m in range(1, 300):
            m2 = 2 * m
            for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
                d = 1 + aa * d
                d = 1 / (d if abs(d) > tiny else tiny)
                c = 1 + aa / c
                c = c if abs(c) > tiny else tiny
                h *= d * c
            if abs(d * c - 1) < 1e-12:
                break
        return h
    a, b = df / 2, 0.5
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)) if 0 < x < 1 else 0
    ib = bt * betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - bt * betacf(b, a, 1 - x) / b
    return 1 - 0.5 * ib if t > 0 else 0.5 * ib


@tool("t_test", "Prueba t de Welch: ¿difieren las medias de dos muestras? (t, gl, p-valor)",
      params={"a": {"type": "array"}, "b": {"type": "array"}}, required=["a", "b"], tags=T)
def t_test(ctx, a, b):
    a, b = [float(x) for x in a], [float(x) for x in b]
    va, vb = stdev(a) ** 2 / len(a), stdev(b) ** 2 / len(b)
    t = (mean(a) - mean(b)) / math.sqrt(va + vb or 1e-12)
    df = (va + vb) ** 2 / ((va ** 2 / (len(a) - 1) if len(a) > 1 else 0) + (vb ** 2 / (len(b) - 1) if len(b) > 1 else 0) or 1e-12)
    p = 2 * (1 - _t_cdf(abs(t), df))
    return rnd({"t": t, "df": df, "p_value": p, "significant_0.05": p < 0.05, "mean_a": mean(a), "mean_b": mean(b)})


@tool("chi_square", "Prueba chi-cuadrado de independencia sobre una tabla de contingencia",
      params={"table": {"type": "array", "description": "matriz de frecuencias"}}, required=["table"], tags=T)
def chi_square(ctx, table):
    O = [[float(v) for v in r] for r in table]
    rs, cs, n = [sum(r) for r in O], [sum(c) for c in zip(*O)], sum(map(sum, O))
    chi = sum((O[i][j] - rs[i] * cs[j] / n) ** 2 / (rs[i] * cs[j] / n) for i in range(len(O)) for j in range(len(cs))
              if rs[i] * cs[j])
    df = (len(O) - 1) * (len(cs) - 1)
    # p-valor con la gamma incompleta regularizada superior (serie)
    def gammainc_upper(s, x):
        if x <= 0:
            return 1.0
        term = total = 1.0 / s
        k = s
        for _ in range(500):
            k += 1
            term *= x / k
            total += term
            if term < total * 1e-12:
                break
        return 1 - total * math.exp(-x + s * math.log(x) - math.lgamma(s))
    p = gammainc_upper(df / 2, chi / 2) if df else 1.0
    return rnd({"chi2": chi, "df": df, "p_value": max(0.0, p), "significant_0.05": p < 0.05})


@tool("moving_average", "Media móvil (simple o exponencial) de una serie",
      params={"values": {"type": "array"}, "window": {"type": "integer"}, "kind": {"type": "string"}},
      required=["values"], tags=T)
def moving_average(ctx, values, window=3, kind="simple"):
    xs = [float(v) for v in values]
    if kind == "exponential":
        alpha, out = 2 / (window + 1), []
        for x in xs:
            out.append(x if not out else alpha * x + (1 - alpha) * out[-1])
        return rnd(out)
    return rnd([mean(xs[max(0, i - window + 1):i + 1]) for i in range(len(xs))])


@tool("percentiles", "Percentiles de una columna o lista de números",
      params={"values": {"type": "array"}, "path": {"type": "string"}, "column": {"type": "string"},
              "q": {"type": "array", "description": "p. ej. [5, 50, 95]"}}, tags=T)
def percentiles(ctx, values=None, path=None, column=None, q=None):
    xs = [float(v) for v in values] if values is not None else col_values(load_rows(ctx, path), column)
    return rnd({f"p{p}": quantile(xs, float(p) / 100) for p in (q or [5, 25, 50, 75, 95])})


_UNITS = {
    "longitud": {"m": 1, "km": 1000, "cm": .01, "mm": .001, "mi": 1609.344, "yd": .9144, "ft": .3048, "in": .0254},
    "masa": {"kg": 1, "g": .001, "mg": 1e-6, "t": 1000, "lb": .45359237, "oz": .028349523},
    "tiempo": {"s": 1, "ms": .001, "min": 60, "h": 3600, "d": 86400},
    "datos": {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3},
    "velocidad": {"m/s": 1, "km/h": 1 / 3.6, "mph": .44704},
    "área": {"m2": 1, "km2": 1e6, "ha": 1e4, "cm2": 1e-4},
    "volumen": {"l": 1, "ml": .001, "m3": 1000, "gal": 3.785411784},
}


@tool("unit_convert", "Convierte unidades (longitud, masa, tiempo, datos, velocidad, área, volumen, temperatura)",
      params={"value": {"type": "number"}, "from_unit": {"type": "string"}, "to_unit": {"type": "string"}},
      required=["value", "from_unit", "to_unit"], tags=T)
def unit_convert(ctx, value, from_unit, to_unit):
    f, t = from_unit.lower(), to_unit.lower()
    temps = {"c", "f", "k"}
    if f in temps and t in temps:
        c = value if f == "c" else (value - 32) * 5 / 9 if f == "f" else value - 273.15
        return round(c if t == "c" else c * 9 / 5 + 32 if t == "f" else c + 273.15, 6)
    for table in _UNITS.values():
        if f in table and t in table:
            return round(value * table[f] / table[t], 9)
    return ToolResult(False, error=f"no sé convertir {from_unit} a {to_unit}")


@tool("numeric_calculus", "Derivada o integral numérica de f(x) (Simpson) y búsqueda de raíces (bisección)",
      params={"op": {"type": "string", "description": "derivative|integral|root"}, "f": {"type": "string"},
              "x": {"type": "number"}, "a": {"type": "number"}, "b": {"type": "number"}},
      required=["op", "f"], tags=T)
def numeric_calculus(ctx, op, f, x=0.0, a=0.0, b=1.0):
    fn = lambda v: safe_eval(f, {"x": v})  # noqa: E731
    if op == "derivative":
        h = 1e-5
        return round((fn(x + h) - fn(x - h)) / (2 * h), 8)
    if op == "integral":
        n = 1000
        h = (b - a) / n
        s = fn(a) + fn(b) + sum((4 if i % 2 else 2) * fn(a + i * h) for i in range(1, n))
        return round(s * h / 3, 10)
    if op == "root":
        fa, fb = fn(a), fn(b)
        if fa * fb > 0:
            return ToolResult(False, error="f(a) y f(b) deben tener signos distintos")
        for _ in range(200):
            m = (a + b) / 2
            fm = fn(m)
            if abs(fm) < 1e-12:
                break
            a, b, fa = (a, m, fa) if fa * fm < 0 else (m, b, fm)
        return round((a + b) / 2, 10)
    return ToolResult(False, error="op: derivative|integral|root")
