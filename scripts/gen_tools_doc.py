"""Genera docs/HERRAMIENTAS_REFERENCIA.md a partir del registro real de herramientas.

  python scripts/gen_tools_doc.py
"""
from __future__ import annotations

import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from codeforge.tools.base import ToolRegistry  # noqa: E402

GROUPS = {
    "fs": "Ficheros", "shell": "Ejecución, tests y paquetes", "web": "Web y navegador",
    "os_control": "Control del sistema anfitrión", "vision": "Visión",
    "knowledge": "Conocimiento, memoria e interacción", "toolsmith": "Toolsmith (herramientas auto-actualizables)",
    "models_tools": "Gestor de modelos e imágenes",
    "ai_text": "Biblioteca IA · texto y PLN", "ai_retrieval": "Biblioteca IA · embeddings, búsqueda y RAG",
    "ai_llm": "Biblioteca IA · tareas con el modelo local", "ai_data": "Biblioteca IA · datos y tablas",
    "ai_math": "Biblioteca IA · matemáticas y estadística", "ai_ml": "Biblioteca IA · aprendizaje automático",
    "ai_code": "Biblioteca IA · análisis de código", "ai_docs": "Biblioteca IA · documentos y librerías",
}
SCOPES = {"workspace": "workspace", "sandbox": "contenedor PyBox", "host": "**anfitrión** (pasa por la política)"}


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        reg = ToolRegistry(Path(tmp)).load_all()
    by_mod: dict[str, list] = defaultdict(list)
    for spec in reg.tools.values():
        by_mod[spec.fn.__module__.rsplit(".", 1)[-1]].append(spec)
    out = ["# Referencia de herramientas integradas", "",
           "> Generado automáticamente con `python scripts/gen_tools_doc.py` a partir del código. "
           "No editar a mano.", "",
           f"Total: **{len(reg.tools)} herramientas** integradas (+ las que cree el agente). "
           "Parámetros marcados con `?` son opcionales.", "",
           f"De ellas, **{sum('ia' in s.tags for s in reg.tools.values())}** forman la biblioteca de IA (etiqueta `ia`): "
           "en cada paso solo se envían al modelo las más relevantes y el resto se encuentra con `find_tools`.", ""]
    for mod, title in GROUPS.items():
        specs = sorted(by_mod.get(mod, []), key=lambda s: s.name)
        if not specs:
            continue
        out += [f"## {title}", ""]
        for s in specs:
            out += [f"### `{s.name}`", "", s.description + ".", "",
                    f"- **Ámbito:** {SCOPES.get(s.scope, s.scope)}", f"- **Firma:** `{s.signature()}`"]
            if s.params:
                out += ["", "| Parámetro | Tipo | Obligatorio | Descripción |", "|---|---|---|---|"]
                for k, v in s.params.items():
                    desc = v.get("description", "")
                    if v.get("enum"):
                        desc = (desc + " " if desc else "") + "Valores: " + ", ".join(f"`{e}`" for e in v["enum"])
                    t = v.get("type", "any")
                    out.append(f"| `{k}` | {' o '.join(t) if isinstance(t, list) else t} | {'sí' if k in s.required else 'no'} | {desc} |")
            out.append("")
    dest = ROOT / "docs" / "HERRAMIENTAS_REFERENCIA.md"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text("\n".join(out), encoding="utf-8")
    print(f"Escrito {dest} ({len(reg.tools)} herramientas)")


if __name__ == "__main__":
    main()
