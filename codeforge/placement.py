"""Dónde se carga cada componente: VRAM (GPU) o RAM (CPU), con «auto» = lo que decide llama.cpp / sd.cpp.

    llm.placement:   model (auto | vram | ram | nº de capas en VRAM), kv_cache, moe (auto | ram | nº de capas
                     con expertos en RAM), vision, embeddings
    image.placement: model, text_encoders, vae, controlnet
"""
from __future__ import annotations

from typing import Any

PLACES = ("auto", "vram", "ram")

# clave -> (sección, etiqueta, ayuda); el orden es el de la WebUI
COMPONENTS: dict[str, tuple[str, str, str]] = {
    "llm.placement.model": ("llm", "Modelo de lenguaje", "Pesos del modelo. Un número = capas en VRAM; el resto va a RAM"),
    "llm.placement.kv_cache": ("llm", "Caché de contexto (KV)", "Crece con el contexto. En RAM libera VRAM para más capas"),
    "llm.placement.moe": ("llm", "Expertos MoE", "Solo modelos MoE (Qwen3-30B-A3B, gpt-oss…). Un número = capas con expertos en RAM"),
    "llm.placement.vision": ("llm", "Visión (mmproj)", "Proyector de imágenes"),
    "llm.placement.embeddings": ("llm", "Embeddings", "Servidor de embeddings de la memoria y el grafo"),
    "image.placement.model": ("image", "Modelo de imagen", "En RAM se copia a VRAM solo mientras genera (más lento, cabe más)"),
    "image.placement.text_encoders": ("image", "Codificadores de texto", "CLIP, T5 o el LLM de texto de Flux/SD3"),
    "image.placement.vae": ("image", "VAE", "Decodificador de la imagen final"),
    "image.placement.controlnet": ("image", "ControlNet", "Modelo de guía"),
}


def _place(v: Any) -> str | int:
    """Normaliza un valor: 'auto' | 'vram' | 'ram' | entero >= 0."""
    if isinstance(v, bool):
        return "auto"
    if isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit()):
        return max(int(v), 0)
    v = str(v or "auto").strip().lower()
    return v if v in PLACES else "auto"


def llama_args(llm: dict) -> list[str]:
    """Argumentos de llama-server para el modelo de lenguaje según llm.placement (y llm.n_gpu_layers)."""
    p = llm.get("placement") or {}
    model = _place(p.get("model"))
    ngl = {"auto": llm.get("n_gpu_layers", -1), "vram": 999, "ram": 0}.get(model, model)
    args = ["-ngl", str(ngl)]
    if _place(p.get("kv_cache")) == "ram":
        args.append("--no-kv-offload")
    moe = _place(p.get("moe"))
    if moe == "ram":
        args.append("--cpu-moe")
    elif isinstance(moe, int) and moe > 0:
        args += ["--n-cpu-moe", str(moe)]
    if _place(p.get("vision")) == "ram":
        args.append("--no-mmproj-offload")
    return args


def embed_ngl(llm: dict) -> str:
    v = _place((llm.get("placement") or {}).get("embeddings"))
    return {"vram": "999", "ram": "0"}.get(v, str(llm.get("n_gpu_layers", -1))) if isinstance(v, str) else str(v)


def sd_args(image: dict) -> list[str]:
    """Argumentos de sd-cli (stable-diffusion.cpp) según image.placement."""
    p = image.get("placement") or {}
    flags = {"model": "--offload-to-cpu", "text_encoders": "--clip-on-cpu", "vae": "--vae-on-cpu",
             "controlnet": "--control-net-cpu"}
    return [f for k, f in flags.items() if _place(p.get(k)) == "ram"]


def describe(cfg) -> list[dict]:
    """Para la WebUI y la CLI: cada componente con su valor actual."""
    return [{"key": k, "section": s, "label": label, "help": h, "value": _place(cfg.get_path(k, "auto"))}
            for k, (s, label, h) in COMPONENTS.items()]
