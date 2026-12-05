"""Detector de bucles del agente (idea del *StuckDetector* de OpenHands, reimplementada).

Los modelos locales pequeños se atascan de formas reconocibles:

* repiten la misma acción con los mismos argumentos (aunque «funcione»),
* alternan entre dos acciones sin avanzar (leer → escribir lo mismo → leer…),
* reciben el mismo error una y otra vez con acciones distintas,
* encadenan muchas lecturas sin escribir ni ejecutar nada.

``detect`` devuelve un aviso en lenguaje natural para el siguiente paso, o ``None``.
"""
from __future__ import annotations

import json

READ_ONLY = {"read_file", "list_dir", "search_code", "code_graph", "recall", "graph_search", "find_tools",
             "view_tool", "list_plugins", "repo_map", "installed_models", "system_info"}


def _key(h: dict) -> str:
    return h.get("action", "") + json.dumps(h.get("args", {}), sort_keys=True, ensure_ascii=False)


def _err(h: dict) -> str:
    return "" if h.get("ok") else (h.get("result") or "")[:300]


def detect(history: list[dict]) -> str | None:
    h = [x for x in history if x.get("action") != "finish"]
    if len(h) >= 3 and len({_key(x) for x in h[-3:]}) == 1:
        return (f"Has repetido «{h[-1]['action']}» con los mismos argumentos 3 veces seguidas. Eso no avanza: "
                "cambia de enfoque (otra herramienta, otros argumentos o replantea el plan).")
    if len(h) >= 6:
        a, b = _key(h[-1]), _key(h[-2])
        if a != b and all(_key(h[-1 - i]) == (a if i % 2 == 0 else b) for i in range(6)):
            return ("Estás alternando entre las mismas dos acciones sin progresar. Para, analiza el último "
                    "resultado y haz algo distinto.")
    if len(h) >= 3:
        errs = [_err(x) for x in h[-3:]]
        if errs[0] and len(set(errs)) == 1:
            return ("El mismo error se ha repetido 3 veces. Lee el mensaje con atención, busca la causa raíz "
                    "(fichero, línea, dependencia que falta) y corrígela antes de volver a intentarlo.")
    if len(h) >= 8 and all(x.get("action") in READ_ONLY for x in h[-8:]):
        return ("Llevas 8 pasos solo leyendo. Ya tienes contexto suficiente: escribe o edita el código y "
                "ejecútalo.")
    return None
