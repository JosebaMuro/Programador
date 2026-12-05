"""Visión: analizar imágenes y localizar/clicar elementos de la interfaz con el modelo multimodal."""
from __future__ import annotations

from codeforge.llm import user_message
from codeforge.tools.base import ToolResult, tool
from codeforge.tools.builtin.os_control import _gui, take_screenshot

LOCATE_SCHEMA = {
    "type": "object",
    "properties": {"found": {"type": "boolean"}, "x": {"type": "integer"}, "y": {"type": "integer"},
                   "confidence": {"type": "number"}, "note": {"type": "string"}},
    "required": ["found", "x", "y"],
}


def _need_vision(ctx):
    if not ctx.llm.supports_vision:
        raise RuntimeError("El modelo cargado no tiene visión. Configura llm.mmproj_path con un proyector multimodal.")


@tool("analyze_image", "Describe o responde preguntas sobre una imagen (captura, diagrama, UI, error en pantalla…)",
      params={"path": {"type": "string"}, "question": {"type": "string"}}, required=["path"], tags=["vision"])
def analyze_image(ctx, path, question="Describe con detalle lo que se ve, incluyendo textos y errores."):
    _need_vision(ctx)
    p = ctx.policy.check_path(path, write=False)
    return ctx.llm.chat([{"role": "system", "content": "Eres un analista visual preciso. Responde en español."},
                         user_message(question, [p])], max_tokens=1200)


def locate(ctx, description: str) -> dict:
    _need_vision(ctx)
    shot, real = take_screenshot(ctx, grid=True)
    from PIL import Image  # type: ignore

    w, _h = Image.open(shot).size
    prompt = (f"La imagen es una captura de pantalla con rejilla magenta cada 100 px (etiquetas = píxeles de la "
              f"imagen, ancho {w}). Localiza: «{description}». Devuelve JSON con el CENTRO del elemento en "
              f"píxeles de la imagen: {{found, x, y, confidence, note}}.")
    data = ctx.llm.chat_json([user_message(prompt, [shot])], schema=LOCATE_SCHEMA)
    scale = real[0] / w
    data["x"], data["y"] = int(data.get("x", 0) * scale), int(data.get("y", 0) * scale)
    data["screenshot"] = str(shot)
    return data


@tool("locate_on_screen", "Encuentra un elemento de la pantalla por descripción y devuelve sus coordenadas reales",
      params={"description": {"type": "string"}}, required=["description"], scope="host", tags=["vision"])
def locate_on_screen(ctx, description):
    d = locate(ctx, description)
    return ToolResult(d.get("found", False), d, error="" if d.get("found") else f"No encontrado: {d}",
                      images=[d["screenshot"]])


@tool("click_element", "Localiza visualmente un elemento ('botón Guardar', 'icono de Chrome') y hace clic en él",
      params={"description": {"type": "string"}, "double": {"type": "boolean"}},
      required=["description"], scope="host", tags=["vision"])
def click_element(ctx, description, double=False):
    d = locate(ctx, description)
    if not d.get("found"):
        return ToolResult(False, error=f"No se encontró «{description}»", images=[d["screenshot"]])
    g = _gui()
    (g.doubleClick if double else g.click)(d["x"], d["y"])
    return f"Clic en «{description}» en ({d['x']},{d['y']}) conf={d.get('confidence')}"
