"""Gestor de modelos para el agente y el chat: listar, activar y generar imágenes."""
from __future__ import annotations

import time

from codeforge.models import KINDS, ModelManager
from codeforge.tools.base import tool

T = ["modelos"]


def _mm(ctx) -> ModelManager:
    mm = ctx.extras.get("models")
    if mm is None:
        mm = ctx.extras["models"] = ModelManager(ctx.cfg)
    return mm


@tool("installed_models", "Lista los modelos de IA instalados (lenguaje, visión, embeddings, imagen, LoRA, ControlNet, VAE…) "
      "y cuáles están activos", params={"kind": {"type": "string", "description": "filtra por tipo: " + ", ".join(KINDS)}},
      tags=T)
def installed_models(ctx, kind=""):
    mm = _mm(ctx)
    models = mm.scan()
    rows = [f"{'★ ' if m['active'] else ''}{m['path']} · {m['kind']}"
            + "".join(f" · {x}" for x in (m["family"], m["params"], m["quant"], m["size_h"]) if x)
            + (f" · activo: {', '.join(m['active'])}" if m["active"] else "")
            for m in models if not kind or m["kind"] == kind]
    return {"modelos": rows or ["(ninguno)"], "activos": {k: v for k, v in mm.active().items() if v}}


@tool("activate_model", "Activa un modelo en su papel (lenguaje, visión, embeddings, imagen, LoRA con peso, ControlNet, "
      "VAE…). Los de lenguaje se aplican al reiniciar llama-server",
      params={"path": {"type": "string", "description": "ruta o nombre del fichero"},
              "role": {"type": "string", "description": "papel (vacío = el de su tipo)"},
              "weight": {"type": "number", "description": "peso de la LoRA"}},
      required=["path"], scope="host", tags=T)
def activate_model(ctx, path, role="", weight=1.0):
    return _mm(ctx).activate(path, role or None, weight)


@tool("generate_image", "Genera una imagen con el modelo de imagen activo (más LoRA, VAE y ControlNet activos) "
      "usando stable-diffusion.cpp. Devuelve la ruta del PNG en el workspace",
      params={"prompt": {"type": "string"}, "negative": {"type": "string"},
              "width": {"type": "integer"}, "height": {"type": "integer"}, "steps": {"type": "integer"},
              "seed": {"type": "integer"}, "init_image": {"type": "string", "description": "imagen base (img2img)"},
              "control_image": {"type": "string", "description": "imagen guía para ControlNet"},
              "out": {"type": "string", "description": "ruta de salida en el workspace"}},
      required=["prompt"], tags=T + ["imagen"])
def generate_image(ctx, prompt, negative="", width=0, height=0, steps=0, seed=-1, init_image="", control_image="",
                   out=""):
    dest = ctx.policy.check_path(out or f"imagenes/{time.strftime('%Y%m%d-%H%M%S')}.png", True)
    kw = {k: str(ctx.policy.check_path(v, False)) for k, v in (("init_image", init_image),
                                                              ("control_image", control_image)) if v}
    r = _mm(ctx).generate_image(prompt, dest, negative=negative, width=width, height=height, steps=steps,
                                seed=seed, llm=getattr(ctx, "llm", None), **kw)
    ctx.touched_files.add(str(dest))
    return r
