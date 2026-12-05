"""Configuración central de CodeForge (YAML + valores por defecto)."""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

DEFAULTS: dict[str, Any] = {
    "llm": {
        # backend: "freellmapi" (predeterminado desde 1.9.0: router FreeLLMAPI con los niveles gratuitos de
        #                       muchos proveedores; si no está disponible pasa solo a llama.cpp local)
        #          "server" (llama-server HTTP, 100 % local: visión + JSON schema)
        #          "inproc" (llama-cpp-python en el mismo proceso)
        #          "mock"   (pruebas sin modelo)
        "backend": "freellmapi",
        "freellmapi": {
            "url": "",                # vacío = busca el router en 127.0.0.1:3001 (Docker) y :31415 (app de escritorio)
            "api_key": "",            # clave unificada «freellmapi-…» (o variable de entorno FREELLMAPI_API_KEY)
            "model": "auto",          # auto | auto:fast | auto:smart | auto:<perfil> | id de un modelo concreto
            "vision": True,           # enviar imágenes (necesita un modelo con visión en tu cadena)
            "fallback": True,         # si FreeLLMAPI falla, usar llama.cpp local (llm.model_path)
            "timeout": 300,
        },
        "local_backend": "server",    # respaldo local de freellmapi: server (llama-server) | inproc
        "server_url": "http://127.0.0.1:8080",
        "model_path": "models/model.gguf",
        "mmproj_path": "",            # proyector multimodal para visión (Qwen2.5-VL, Gemma 3, LLaVA…)
        "embed_model_path": "",       # modelo GGUF de embeddings (opcional; se sirve en el puerto siguiente)
        "lora_paths": [],             # adaptadores LoRA GGUF del modelo de lenguaje
        "server_bin": "",             # ruta a llama-server (vacío: <carpeta>/bin o PATH)
        "threads": 0,                 # hilos de CPU (0 = automático de llama.cpp)
        "extra_args": [],             # argumentos extra para llama-server (la app Android fija los suyos)
        "n_ctx": 16384,
        "n_gpu_layers": -1,
        # dónde va cada componente: auto | vram | ram (model admite nº de capas en VRAM; moe, nº de capas con
        # expertos en RAM). auto = n_gpu_layers y lo que decida llama.cpp. Ver docs/HARDWARE_Y_DRIVERS.md
        "placement": {"model": "auto", "kv_cache": "auto", "moe": "auto", "vision": "auto", "embeddings": "auto"},
        "temperature": 0.2,
        "max_tokens": 2048,
        "timeout": 600,
        "allow_remote": False,        # True solo si llama-server corre en OTRA máquina tuya
    },
    # sin conexión: desactiva las herramientas que usan internet (búsqueda web, descargas, navegador,
    # instalar paquetes) y FreeLLMAPI: la inferencia pasa a ser solo llama.cpp local.
    "offline": False,
    "agent": {
        "max_steps": 40,
        "replan_after_failures": 3,
        "observation_max_chars": 6000,
        "verify_with_tests": True,
        "auto_commit": True,         # si el workspace es un repo git, un commit por tarea terminada
        "language": "es",
    },
    "workspace": {"root": "workspace"},
    "sandbox": {
        # PyBox: contenedor propio en Python. "auto": PyBox si el sistema lo permite, si no "local"
        "mode": "auto",            # auto | pybox | local
        "network": False,          # red dentro del contenedor
        "timeout": 180,            # segundos por comando
        "cpu_seconds": 120,
        "memory_mb": 2048,
        "pids": 256,               # procesos máximos
        "cpus": 2,                 # solo con cgroups (systemd)
        "file_mb": 2048,           # tamaño máximo de fichero
        "tmp_mb": 512,             # /tmp en memoria
        "cgroups": "auto",         # auto | off
        "seccomp": True,
        "python_env": True,        # entorno Python propio del contenedor en <workspace>/.venv
        "python_packages": ["pytest"],
        "extra_ro": [],            # rutas del anfitrión visibles en solo lectura
        "extra_rw": [],            # rutas del anfitrión escribibles
        "state_dir": "data/pybox",
    },
    "safety": {
        # "safe": solo sandbox/workspace | "ask": confirma acciones en el anfitrión | "auto": sin preguntar
        "mode": "ask",
        "deny_patterns": [
            r"rm\s+-rf\s+/(\s|$)", r"mkfs", r":\(\)\s*\{", r"dd\s+if=.*of=/dev/",
            r"format\s+[a-z]:", r"shutdown", r"reboot", r"del\s+/[sq].*\\windows",
        ],
    },
    "memory": {
        "db": "data/memory.db",
        "top_k": 6,
        "context_tokens": 0,         # tokens de contexto que gestiona la memoria (0 = llm.n_ctx)
        "graph_nodes": 6,            # nodos del grafo que se añaden al prompt
        "big_message_share": 0.5,    # un mensaje mayor que esta fracción del contexto se trocea y se guarda en el grafo
    },
    "chat": {
        "tools": True,               # el chat puede usar herramientas
        "max_tool_calls": 4,         # herramientas por mensaje como máximo
        "auto_learn": "smart",       # off | smart (aprende de afirmaciones) | always
        "temperature": 0.4,
    },
    "tools": {"user_dir": "data/tools", "auto_reload": True,
              "select": True,         # solo envía al modelo las herramientas de IA relevantes
              "ia_top_k": 10},
    "webui": {
        "theme": "forja",            # tema visual de la WebUI (ver docs/TEMAS.md)
        "theme_mode": "auto",        # auto (sigue al sistema) | light | dark
        "themes_dir": "data/themes", # temas propios (*.json); un nombre igual sustituye al incluido
        "avatar": "",                # vacío = grafo animado; o ruta a una imagen propia (png/jpg/webp/gif/svg)
    },
    "models": {
        "dir": "models",             # carpeta de modelos de CodeForge (descargas e importaciones)
        "extra_dirs": [],            # otras carpetas a vigilar (p. ej. las de ComfyUI o Automatic1111)
        "state": "data/models.json", # tipos corregidos, alias, notas y caché de cabeceras
    },
    "image": {                       # generación de imágenes con stable-diffusion.cpp (sd-cli)
        "sd_bin": "",                # ruta a sd-cli (vacío: <carpeta>/bin o PATH)
        "model": "", "vae": "", "loras": [], "controlnet": "", "upscaler": "",
        "clip_l": "", "clip_g": "", "t5xxl": "", "text_llm": "", "embd_dir": "",
        "width": 0, "height": 0, "steps": 0, "cfg_scale": 0, "sampler": "", "threads": 0,  # 0/vacío = según el modelo
        "placement": {"model": "auto", "text_encoders": "auto", "vae": "auto", "controlnet": "auto"},  # vram | ram
    },
    "android": {                     # solo la app de Android
        "accel": "auto",             # auto (mide y elige) | cpu | gpu | npu
        "autotune": "auto",          # auto (mide hilos/núcleos una vez por modelo) | off | again (repetir)
    },
    "web": {"user_agent": "Mozilla/5.0 (CodeForge local agent)", "timeout": 25},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config(dict):
    """Diccionario con acceso por puntos: cfg.get_path('llm.backend')."""

    home: Path

    @classmethod
    def load(cls, path: str | os.PathLike | None = None, overrides: dict | None = None) -> "Config":
        data: dict = {}
        p = Path(path) if path else Path(os.environ.get("CODEFORGE_CONFIG", "config.yaml"))
        if p.exists() and yaml is not None:
            data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        cfg = cls(_merge(_merge(DEFAULTS, data), overrides or {}))
        cfg.home = (p.parent if p.exists() else Path.cwd()).resolve()
        return cfg

    def get_path(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def resolve(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else (self.home / p).resolve()
