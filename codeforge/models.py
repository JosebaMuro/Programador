"""Gestor de modelos: LLM, visión, embeddings, imagen, LoRA, ControlNet, VAE, escalado y más.

Escanea ``models.dir`` y las carpetas extra (por ejemplo las de ComfyUI o Automatic1111) y reconoce
cada fichero leyendo solo su cabecera (GGUF y safetensors; nunca se des-serializa un .ckpt/.pt).
Después permite cambiar el tipo detectado, activar cada modelo en su papel (se guarda en config.yaml),
descargar de Hugging Face o de una URL, importar y borrar.

Papeles y claves de config.yaml::

    llm         -> llm.model_path            vision     -> llm.mmproj_path
    embedding   -> llm.embed_model_path      llm_lora   -> llm.lora_paths   [lista]
    image       -> image.model               vae        -> image.vae
    lora        -> image.loras  [lista {path, weight}]
    controlnet  -> image.controlnet          upscaler   -> image.upscaler
    clip_l / clip_g / t5xxl / text_llm -> image.<papel>
    textual_inversion -> image.embd_dir (su carpeta)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from codeforge import placement

EXTS = {".gguf", ".safetensors", ".sft", ".ckpt", ".pt", ".pth", ".bin", ".onnx"}

KINDS = {
    "llm": "Lenguaje (chat y código)",
    "vision": "Visión (proyector mmproj)",
    "embedding": "Embeddings (memoria)",
    "image": "Imagen (SD 1.5 / SDXL / SD3 / Flux)",
    "lora": "LoRA",
    "controlnet": "ControlNet",
    "vae": "VAE",
    "text_encoder": "Codificador de texto (CLIP / T5)",
    "textual_inversion": "Embedding de imagen (textual inversion)",
    "upscaler": "Escalado (ESRGAN)",
    "audio": "Voz (Whisper)",
    "other": "Otro",
}

# papel -> (clave de config, es lista)
ROLES = {
    "llm": ("llm.model_path", False), "vision": ("llm.mmproj_path", False),
    "embedding": ("llm.embed_model_path", False), "llm_lora": ("llm.lora_paths", True),
    "image": ("image.model", False), "vae": ("image.vae", False), "lora": ("image.loras", True),
    "controlnet": ("image.controlnet", False), "upscaler": ("image.upscaler", False),
    "clip_l": ("image.clip_l", False), "clip_g": ("image.clip_g", False), "t5xxl": ("image.t5xxl", False),
    "text_llm": ("image.text_llm", False), "textual_inversion": ("image.embd_dir", False),
}
LLM_ROLES = {"llm", "vision", "embedding", "llm_lora"}  # cambiarlos requiere reiniciar llama-server

# carpetas típicas de ComfyUI / Automatic1111 / Forge -> tipo
FOLDER_HINTS = {
    "checkpoints": "image", "stable-diffusion": "image", "unet": "image", "diffusion_models": "image",
    "loras": "lora", "lora": "lora", "lycoris": "lora", "controlnet": "controlnet", "t2i_adapter": "controlnet",
    "vae": "vae", "vae_approx": "vae", "upscale_models": "upscaler", "esrgan": "upscaler", "realesrgan": "upscaler",
    "embeddings": "textual_inversion", "clip": "text_encoder", "text_encoders": "text_encoder",
    "llm": "llm", "whisper": "audio", "mmproj": "vision", "embedding_models": "embedding",
}

FTYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S",
          12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K",
          19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S", 22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL",
          26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S", 29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16",
          36: "TQ1_0", 37: "TQ2_0", 38: "MXFP4"}
QUANT_RE = re.compile(r"(?i)(?<![a-z0-9])(i?q\d_[a-z0-9_]+|q\d_\d|bf16|f16|f32|fp16|fp8|mxfp4)(?![a-z0-9])")
EMBED_ARCHS = {"bert", "nomic-bert", "nomic-bert-moe", "jina-bert-v2", "jina-bert-v3", "neo-bert", "modern-bert"}


# ---------------------------------------------------------------- lectura de cabeceras
def read_gguf(path: Path, max_tensors: int = 4000) -> dict:
    """Metadatos (sin arrays grandes) y nombres de tensores de un GGUF."""
    with open(path, "rb", buffering=1 << 20) as f:
        if f.read(4) != b"GGUF":
            raise ValueError("no es GGUF")
        version = struct.unpack("<I", f.read(4))[0]
        if version < 2:
            raise ValueError("GGUF v1 no soportado")
        n_tensors, n_kv = struct.unpack("<QQ", f.read(16))

        def rstr() -> str:
            n = struct.unpack("<Q", f.read(8))[0]
            return f.read(n).decode("utf-8", "replace")

        scal = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}

        def rval(t: int):
            if t in scal:
                fmt = scal[t]
                return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]
            if t == 8:
                return rstr()
            if t == 9:
                it, n = struct.unpack("<IQ", f.read(12))
                if it in scal:  # array numérico: se salta de golpe
                    size = struct.calcsize(scal[it]) * n
                    if n <= 16:
                        return [struct.unpack(scal[it], f.read(struct.calcsize(scal[it])))[0] for _ in range(n)]
                    f.seek(size, 1)
                    return f"[{n} valores]"
                items = [rval(it) for _ in range(n)]
                return items if n <= 16 else f"[{n} valores]"
            raise ValueError(f"tipo GGUF desconocido {t}")

        meta = {}
        for _ in range(n_kv):
            k = rstr()
            meta[k] = rval(struct.unpack("<I", f.read(4))[0])
        names, params = [], 0
        for i in range(n_tensors):
            name = rstr()
            nd = struct.unpack("<I", f.read(4))[0]
            dims = struct.unpack(f"<{nd}Q", f.read(8 * nd))
            f.read(12)  # tipo + offset
            n = 1
            for d in dims:
                n *= d
            params += n
            if i < max_tensors:
                names.append(name)
    return {"meta": meta, "tensors": names, "n_tensors": n_tensors, "params": params}


def read_safetensors(path: Path) -> dict:
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        if n > 200_000_000:
            raise ValueError("cabecera safetensors demasiado grande")
        head = json.loads(f.read(n))
    meta = head.pop("__metadata__", None) or {}
    params, dtypes = 0, {}
    for v in head.values():
        c = 1
        for d in v.get("shape", []):
            c *= d
        params += c
        dtypes[v.get("dtype")] = dtypes.get(v.get("dtype"), 0) + c
    dtype = max(dtypes, key=dtypes.get) if dtypes else ""
    return {"meta": meta, "tensors": list(head), "params": params, "dtype": dtype}


# ---------------------------------------------------------------- clasificación
def _family(keys: list[str], meta: dict) -> str:
    spec = " ".join(str(meta.get(k, "")) for k in ("modelspec.architecture", "ss_base_model_version")).lower()
    for pat, fam in (("flux", "Flux"), ("sd3", "SD3"), ("stable-diffusion-v3", "SD3"), ("xl", "SDXL"),
                     ("v2", "SD2"), ("sd_v1", "SD 1.5"), ("v1", "SD 1.5")):
        if pat in spec:
            return fam
    s = "\n".join(keys[:6000])
    if re.search(r"double_blocks|single_blocks|single_transformer_blocks|lora_unet_double", s):
        return "Flux"
    if "joint_blocks" in s or "context_embedder" in s:
        return "SD3"
    if re.search(r"conditioner\.embedders\.1|lora_te2_|add_embedding\.|label_emb\.|text_encoder_2", s):
        return "SDXL"
    if "cond_stage_model.model." in s:
        return "SD2"
    if re.search(r"cond_stage_model\.transformer|lora_te_|lora_unet_|control_model\.|model\.diffusion_model\.", s):
        return "SD 1.5"
    return ""


def classify_tensors(keys: list[str], meta: dict) -> tuple[str, str]:
    """(tipo, familia) a partir de los nombres de tensores de un safetensors (o GGUF de stable-diffusion.cpp)."""
    s = "\n".join(keys[:6000])
    has = lambda pat: re.search(pat, s, re.M) is not None  # noqa: E731
    net = str(meta.get("ss_network_module", "")) + str(meta.get("modelspec.architecture", ""))
    if "lora" in net.lower() or "lycoris" in net.lower() or has(r"lora_(up|down|A|B)\b|\.lora_[AB]\.|lora\.(up|down)|"
                                                                    r"\.(lokr|hada)_w|^lora_(te|unet)"):
        return "lora", _family(keys, meta)
    if has(r"^control_model\.|input_hint_block|controlnet_cond_embedding|^controlnet_"):
        return "controlnet", _family(keys, meta)
    if keys and len(keys) <= 6 and has(r"^(emb_params|string_to_param|clip_[lg])"):
        return "textual_inversion", _family(keys, meta)
    if has(r"model\.diffusion_model\.|^double_blocks\.|^joint_blocks\.|^single_transformer_blocks\.|"
           r"^transformer_blocks\.\d+\.attn|^down_blocks\.\d+.*\n?(.|\n)*time_embedding"):
        return "image", _family(keys, meta)
    if keys and all(re.match(r"(first_stage_model\.)?(encoder|decoder|quant_conv|post_quant_conv)\b", k) for k in keys) \
            and has(r"decoder"):
        return "vae", _family(keys, meta)
    if has(r"^(model\.\d+\.(weight|sub)|conv_first\.weight|RRDB_trunk|body\.\d+\.rdb)"):
        return "upscaler", ""
    if has(r"^(model\.)?encoder\.conv1\.|decoder\.token_embedding"):
        return "audio", ""
    if has(r"^(text_model\.|text_encoders\.|encoder\.block\.\d+\.layer|shared\.weight)"):
        return "text_encoder", ""
    if has(r"embeddings\.word_embeddings") and has(r"encoder\.layer\.\d+"):
        return "embedding", ""
    if has(r"(^|\.)layers\.\d+\.(self_attn|mlp)|^lm_head|^transformer\.h\.\d+"):
        return "llm", ""
    return "other", ""


def detect(path: Path) -> dict:
    """Tipo, familia, arquitectura, cuantización y parámetros de un fichero de modelo."""
    ext = path.suffix.lower()
    info: dict = {"format": ext.lstrip("."), "kind": "other", "family": "", "arch": "", "quant": "", "params": 0,
                  "context": 0, "warnings": [], "standalone": True, "role_hint": ""}
    name = path.name.lower()
    try:
        if ext == ".gguf":
            g = read_gguf(path)
            m, keys = g["meta"], g["tensors"]
            arch = str(m.get("general.architecture", ""))
            info.update(arch=arch, params=g["params"], title=m.get("general.name", ""),
                        quant=FTYPES.get(m.get("general.file_type"), ""),
                        context=int(m.get(f"{arch}.context_length", 0) or 0))
            gtype = str(m.get("general.type", ""))
            if gtype == "mmproj" or arch == "clip" or "clip.has_vision_encoder" in m:
                info["kind"] = "vision"
            elif gtype == "adapter" or "adapter.type" in m:
                info.update(kind="lora", family="LLM", role_hint="llm_lora")
            elif arch == "t5encoder":
                info["kind"] = "text_encoder"
            elif arch in EMBED_ARCHS or f"{arch}.pooling_type" in m or ("embed" in name and arch):
                info["kind"] = "embedding"
            elif arch:
                info["kind"] = "llm"
            else:  # GGUF de stable-diffusion.cpp / city96 (sin arquitectura de llama.cpp)
                info["kind"], info["family"] = classify_tensors(keys, m)
                info["standalone"] = any(k.startswith("first_stage_model.") for k in keys)
        elif ext in (".safetensors", ".sft"):
            st = read_safetensors(path)
            info["kind"], info["family"] = classify_tensors(st["tensors"], st["meta"])
            info.update(params=st["params"], quant=st["dtype"], arch=str(st["meta"].get("modelspec.architecture", "")))
            info["standalone"] = any(k.startswith("first_stage_model.") for k in st["tensors"])
            if info["kind"] == "llm":
                info["warnings"].append("formato Hugging Face: llama.cpp necesita convertirlo a GGUF")
        else:
            info["warnings"].append("formato pickle (.ckpt/.pt/.bin): puede ejecutar código al cargarse; "
                                    "mejor usa la versión .safetensors")
    except Exception as e:  # noqa: BLE001
        info["warnings"].append(f"no se pudo leer la cabecera: {e}")
    if info["kind"] == "other":  # pistas por carpeta o nombre
        for part in reversed([p.lower() for p in path.parts[:-1]]):
            if part in FOLDER_HINTS:
                info["kind"] = FOLDER_HINTS[part]
                break
        else:
            for pat, kind in (("mmproj", "vision"), ("controlnet", "controlnet"), ("control_", "controlnet"),
                              ("lora", "lora"), ("vae", "vae"), ("esrgan", "upscaler"), ("whisper", "audio"),
                              ("ggml-", "audio"), ("embed", "embedding"), ("t5xxl", "text_encoder"),
                              ("clip_l", "text_encoder"), ("clip_g", "text_encoder")):
                if pat in name:
                    info["kind"] = kind
                    break
    if not info["quant"]:
        m = QUANT_RE.search(path.stem)
        info["quant"] = m.group(1).upper() if m else ""
    if info["kind"] == "text_encoder":
        info["role_hint"] = ("t5xxl" if "t5" in name or info["arch"] == "t5encoder" else "clip_g" if "clip_g" in name
                             else "text_llm" if re.search(r"qwen|llama|gemma|mistral", name) else "clip_l")
    return info


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


def human_params(n: int) -> str:
    return "" if n < 1000 else f"{n / 1e9:.1f}B" if n >= 1e9 else f"{n / 1e6:.0f}M" if n >= 1e6 else f"{n / 1e3:.0f}K"


# ---------------------------------------------------------------- llama-server
def stop_llama_server(port: int) -> int:
    """Detiene los llama-server que escuchan en ``port`` (también el que arrancó la app Android)."""
    killed = 0
    want = {f"--port {port}", f"--port={port}"}
    try:
        import psutil  # type: ignore

        for p in psutil.process_iter(["cmdline"]):
            cmd = " ".join(p.info.get("cmdline") or [])
            if "llama" in cmd and any(w in cmd for w in want):
                p.terminate()
                killed += 1
        return killed
    except ImportError:
        pass
    if os.path.isdir("/proc"):
        for d in os.listdir("/proc"):
            if not d.isdigit() or int(d) == os.getpid():
                continue
            try:
                cmd = Path(f"/proc/{d}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                continue
            if "llama" in cmd and any(w in cmd for w in want):
                try:
                    os.kill(int(d), 15)
                    killed += 1
                except OSError:
                    pass
    return killed


# ---------------------------------------------------------------- gestor
class ModelManager:
    def __init__(self, cfg, config_path: Path | None = None, on_event=None):
        self.cfg = cfg
        self.home = Path(cfg.home)
        self.config_path = Path(config_path) if config_path else self.home / "config.yaml"
        self.dir = cfg.resolve(cfg.get_path("models.dir", "models"))
        self.state_path = cfg.resolve(cfg.get_path("models.state", "data/models.json"))
        self.on_event = on_event or (lambda kind, data: None)
        self.jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ estado
    def _state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"meta": {}, "cache": {}}

    def _save_state(self, st: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state_path)

    def rel(self, p: Path) -> str:
        """Ruta como se guarda en config.yaml: relativa a la carpeta de CodeForge si está dentro."""
        p = Path(p).resolve()
        try:
            return p.relative_to(self.home.resolve()).as_posix()
        except ValueError:
            return str(p)

    def _abs(self, p: str) -> Path:
        pp = Path(str(p)).expanduser()
        return (pp if pp.is_absolute() else self.home / pp).resolve()

    def folders(self) -> list[Path]:
        out = [self.dir]
        for d in self.cfg.get_path("models.extra_dirs", []) or []:
            p = self._abs(d)
            if p not in out:
                out.append(p)
        return out

    # ------------------------------------------------------------ escaneo
    def scan(self) -> list[dict]:
        st = self._state()
        cache, meta = st.get("cache", {}), st.get("meta", {})
        active = self.active_map()
        seen, out = set(), []
        for root in self.folders():
            if not root.is_dir():
                continue
            for p in sorted(root.rglob("*")):
                if p.suffix.lower() not in EXTS or not p.is_file() or p.name.endswith(".part"):
                    continue
                if any(part.startswith(".") for part in p.relative_to(root).parts):
                    continue
                key = str(p.resolve())
                if key in seen:
                    continue
                seen.add(key)
                stt = p.stat()
                c = cache.get(key)
                if not c or c.get("size") != stt.st_size or c.get("mtime") != int(stt.st_mtime):
                    c = {"size": stt.st_size, "mtime": int(stt.st_mtime), "info": detect(p)}
                    cache[key] = c
                info = dict(c["info"])
                rel = self.rel(p)
                user = meta.get(rel, {})
                if p.suffix.lower() == ".bin" and info["kind"] == "other" and stt.st_size < 50_000_000:
                    continue  # .bin pequeños sueltos (tokenizers, optimizadores…) no son modelos
                kind = user.get("kind") or info["kind"]
                out.append({"path": rel, "name": p.name, "folder": self.rel(p.parent), "managed": self.dir in p.parents,
                            "size": stt.st_size, "size_h": human_size(stt.st_size), "kind": kind,
                            "detected": info["kind"], "family": info.get("family", ""), "arch": info.get("arch", ""),
                            "quant": info.get("quant", ""), "params": human_params(info.get("params", 0)),
                            "context": info.get("context", 0), "format": info["format"],
                            "warnings": info.get("warnings", []), "standalone": info.get("standalone", True),
                            "role_hint": info.get("role_hint") or "", "alias": user.get("alias", ""),
                            "notes": user.get("notes", ""), "active": active.get(rel, [])})
        st["cache"] = {k: v for k, v in cache.items() if k in seen}
        self._save_state(st)
        return out

    def summary(self, models: list[dict] | None = None) -> dict:
        models = self.scan() if models is None else models
        by_kind: dict[str, dict] = {}
        for m in models:
            b = by_kind.setdefault(m["kind"], {"count": 0, "size": 0})
            b["count"] += 1
            b["size"] += m["size"]
        try:
            free = shutil.disk_usage(self.dir if self.dir.exists() else self.home).free
        except OSError:
            free = 0
        total = sum(m["size"] for m in models)
        return {"count": len(models), "size": total, "size_h": human_size(total), "free_h": human_size(free),
                "by_kind": {k: dict(v, size_h=human_size(v["size"])) for k, v in by_kind.items()},
                "folders": [{"path": self.rel(f), "exists": f.is_dir()} for f in self.folders()],
                "kinds": KINDS, "roles": list(ROLES), "active": self.active(), "sd_bin": self.sd_binary() or ""}

    # ------------------------------------------------------------ papeles activos
    def active(self) -> dict:
        out = {}
        for role, (key, is_list) in ROLES.items():
            v = self.cfg.get_path(key, [] if is_list else "")
            out[role] = (v or []) if is_list else (v or "")
        return out

    def active_map(self) -> dict[str, list[str]]:
        """ruta relativa -> papeles en los que está activa."""
        m: dict[str, list[str]] = {}
        for role, v in self.active().items():
            vals = v if isinstance(v, list) else [v]
            for item in vals:
                p = item.get("path") if isinstance(item, dict) else item
                if p:
                    m.setdefault(self.rel(self._abs(p)), []).append(role)
        return m

    def _write(self, values: dict) -> None:
        from codeforge.webui.server import set_yaml_values

        text = self.config_path.read_text(encoding="utf-8") if self.config_path.exists() else ""
        if self.config_path.exists():
            self.config_path.with_suffix(".yaml.bak").write_text(text, encoding="utf-8")
        self.config_path.write_text(set_yaml_values(text, values), encoding="utf-8")
        for dotted, val in values.items():  # refleja el cambio en la configuración en memoria
            sec, key = dotted.split(".", 1)
            self.cfg.setdefault(sec, {})[key] = val

    def default_role(self, entry: dict) -> str:
        kind = entry["kind"]
        if kind == "lora":
            return "llm_lora" if entry.get("role_hint") == "llm_lora" or entry.get("format") == "gguf" else "lora"
        if kind == "text_encoder":
            return entry.get("role_hint") or "clip_l"
        return kind if kind in ROLES else ""

    def find(self, path: str) -> dict:
        target = self.rel(self._abs(path))
        for m in self.scan():
            if m["path"] == target or m["name"] == path:
                return m
        raise FileNotFoundError(f"No encuentro el modelo «{path}» en {', '.join(self.rel(f) for f in self.folders())}")

    def activate(self, path: str, role: str | None = None, weight: float = 1.0) -> dict:
        m = self.find(path)
        role = role or self.default_role(m)
        if role not in ROLES:
            raise ValueError(f"Un modelo de tipo «{KINDS.get(m['kind'], m['kind'])}» no tiene papel que activar; "
                             f"cambia su tipo o indica el papel ({', '.join(ROLES)})")
        key, is_list = ROLES[role]
        values: dict = {}
        if role == "textual_inversion":
            values[key] = self.rel(self._abs(m["path"]).parent)
        elif is_list:
            cur = [x for x in (self.cfg.get_path(key) or []) if (x.get("path") if isinstance(x, dict) else x) != m["path"]]
            cur.append({"path": m["path"], "weight": float(weight)} if role == "lora" else m["path"])
            values[key] = cur
        else:
            values[key] = m["path"]
        notes = []
        if role == "llm":  # el proyector de visión debe ser de la misma familia
            mm = self._pair_mmproj(m)
            values["llm.mmproj_path"] = mm or ""
            notes.append(f"visión: {Path(mm).name}" if mm else "sin proyector de visión compatible: visión desactivada")
            if m.get("context") and int(self.cfg.get_path("llm.n_ctx", 0) or 0) > m["context"]:
                values["llm.n_ctx"] = m["context"]
                notes.append(f"contexto ajustado a {m['context']} (máximo del modelo)")
        if role == "image" and not m.get("standalone", True):
            notes.append("solo contiene la red de difusión: activa también su VAE y sus codificadores de texto")
        self._write(values)
        self._android_sync()
        return {"ok": True, "role": role, "path": m["path"], "restart": role in LLM_ROLES, "notes": notes,
                "active": self.active()}

    def deactivate(self, role: str, path: str | None = None) -> dict:
        if role not in ROLES:
            raise ValueError(f"papel desconocido: {role}")
        if role == "llm":
            raise ValueError("El modelo de lenguaje es obligatorio: activa otro en su lugar")
        key, is_list = ROLES[role]
        if is_list and path:
            target = self.rel(self._abs(path))
            val = [x for x in (self.cfg.get_path(key) or [])
                   if self.rel(self._abs(x.get("path") if isinstance(x, dict) else x)) != target]
        else:
            val = [] if is_list else ""
        self._write({key: val})
        self._android_sync()
        return {"ok": True, "restart": role in LLM_ROLES, "active": self.active()}

    def set_lora_weight(self, path: str, weight: float) -> dict:
        target = self.rel(self._abs(path))
        loras = [dict(x, weight=float(weight)) if self.rel(self._abs(x["path"])) == target else x
                 for x in (self.cfg.get_path("image.loras") or [])]
        self._write({"image.loras": loras})
        return {"ok": True, "active": self.active()}

    def _pair_mmproj(self, m: dict) -> str:
        """Proyector mmproj de la misma carpeta cuyo nombre comparte la base del modelo."""
        def base(name: str) -> set[str]:
            s = QUANT_RE.sub("", Path(name).stem.lower()).replace("mmproj", "")
            return {t for t in re.split(r"[-_.\s]+", s) if t and t not in ("gguf", "model", "instruct", "it", "chat")}

        folder = self._abs(m["path"]).parent
        best, score = "", 0.0
        for p in folder.glob("*.gguf"):
            if "mmproj" not in p.name.lower():
                continue
            a, b = base(m["name"]), base(p.name)
            s = len(a & b) / max(len(a | b), 1)
            if s > score:
                best, score = self.rel(p), s
        return best if score >= 0.5 else ""

    def _android_sync(self) -> None:
        """La app Android reescribe model_path al arrancar desde models/model.json: se mantiene coherente."""
        mj = self.dir / "model.json"
        if not mj.exists():
            return
        try:
            data = json.loads(mj.read_text(encoding="utf-8"))
            for field, key in (("weights", "llm.model_path"), ("mmproj", "llm.mmproj_path")):
                v = self.cfg.get_path(key) or ""
                data[field] = Path(self._abs(v)).relative_to(self.dir.resolve()).as_posix() if v else ""
            data["ctx"] = int(self.cfg.get_path("llm.n_ctx", data.get("ctx", 8192)))
            mj.write_text(json.dumps(data), encoding="utf-8")
        except (ValueError, OSError):
            pass  # modelo fuera de models/: la app lo detectará como ausente y avisará

    # ------------------------------------------------------------ edición
    def set_meta(self, path: str, kind: str | None = None, alias: str | None = None, notes: str | None = None) -> dict:
        if kind is not None and kind not in KINDS and kind != "":
            raise ValueError(f"tipo desconocido: {kind}")
        m = self.find(path)
        st = self._state()
        cur = st.setdefault("meta", {}).setdefault(m["path"], {})
        for k, v in (("kind", kind), ("alias", alias), ("notes", notes)):
            if v is not None:
                if v == "":
                    cur.pop(k, None)
                else:
                    cur[k] = v
        self._save_state(st)
        return {"ok": True}

    def delete(self, path: str) -> dict:
        m = self.find(path)
        if not m["managed"]:
            raise PermissionError("Solo se borran ficheros de la carpeta de modelos de CodeForge; "
                                  "este está en una carpeta externa (quítala de la lista si no la quieres ver)")
        if m["active"]:
            raise RuntimeError(f"Está activo como {', '.join(m['active'])}: desactívalo antes de borrarlo")
        p = self._abs(m["path"])
        p.unlink()
        st = self._state()
        st.get("meta", {}).pop(m["path"], None)
        self._save_state(st)
        return {"ok": True, "freed": m["size_h"]}

    def add_folder(self, folder: str) -> dict:
        p = Path(folder).expanduser().resolve()
        if not p.is_dir():
            raise FileNotFoundError(f"No existe la carpeta {p}")
        dirs = list(self.cfg.get_path("models.extra_dirs", []) or [])
        if str(p) not in dirs:
            dirs.append(str(p))
            self._write({"models.extra_dirs": dirs})
        return {"ok": True, "folders": [self.rel(f) for f in self.folders()]}

    def remove_folder(self, folder: str) -> dict:
        target = Path(folder).expanduser().resolve()
        dirs = [d for d in (self.cfg.get_path("models.extra_dirs", []) or []) if self._abs(d) != target]
        self._write({"models.extra_dirs": dirs})
        return {"ok": True}

    def import_file(self, src: str, kind: str | None = None, move: bool = False) -> dict:
        p = Path(src).expanduser().resolve()
        if not p.is_file() or p.suffix.lower() not in EXTS:
            raise FileNotFoundError(f"{p} no es un fichero de modelo ({', '.join(sorted(EXTS))})")
        kind = kind or detect(p)["kind"]
        dest = self.dir / kind / p.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise FileExistsError(f"Ya existe {self.rel(dest)}")
        (shutil.move if move else shutil.copy2)(str(p), str(dest))
        if kind != detect(dest)["kind"]:
            self.set_meta(self.rel(dest), kind=kind)
        return {"ok": True, "path": self.rel(dest)}

    # ------------------------------------------------------------ descargas
    def hf_search(self, query: str, kind: str = "", limit: int = 20) -> list[dict]:
        from urllib.parse import urlencode

        from codeforge.provision import hf_endpoint, http_get

        q = {"search": query, "limit": limit, "sort": "downloads", "direction": -1}
        filt = {"llm": "gguf", "vision": "gguf", "embedding": "gguf", "lora": "lora", "controlnet": "controlnet",
                "image": "diffusers"}.get(kind)
        if filt:
            q["filter"] = filt
        data = json.loads(http_get(f"{hf_endpoint()}/api/models?{urlencode(q)}", timeout=30))
        return [{"repo": d["id"], "downloads": d.get("downloads", 0), "likes": d.get("likes", 0),
                 "tags": [t for t in d.get("tags", []) if ":" not in t][:8]} for d in data]

    def hf_files(self, repo: str) -> list[dict]:
        from codeforge.provision import hf_endpoint, http_get

        info = json.loads(http_get(f"{hf_endpoint()}/api/models/{repo}?blobs=true", timeout=60))
        out = []
        for s in info.get("siblings", []):
            name = s["rfilename"]
            if Path(name).suffix.lower() in EXTS:
                out.append({"name": name, "size": s.get("size") or 0, "size_h": human_size(s.get("size") or 0),
                            "sha256": (s.get("lfs") or {}).get("sha256")})
        return out

    def download(self, url: str = "", repo: str = "", filename: str = "", kind: str = "", background: bool = True) -> dict:
        """Descarga de Hugging Face (repo + fichero, con SHA-256) o de una URL directa a models/<tipo>/."""
        from codeforge.provision import hf_endpoint

        sha = size = None
        if repo:
            if not filename:
                raise ValueError("Indica el fichero del repositorio")
            meta = next((f for f in self.hf_files(repo) if f["name"] == filename), None)
            if not meta:
                raise FileNotFoundError(f"{repo} no tiene {filename}")
            sha, size = meta["sha256"], meta["size"] or None
            url = f"{hf_endpoint()}/{repo}/resolve/main/{filename}"
        if not url.startswith(("https://", "http://")):
            raise ValueError("URL no válida")
        name = Path(filename or url.split("?")[0].rstrip("/").split("/")[-1]).name
        if Path(name).suffix.lower() not in EXTS:
            raise ValueError(f"«{name}» no parece un fichero de modelo ({', '.join(sorted(EXTS))})")
        guess = kind or next((k for pat, k in (("mmproj", "vision"), ("lora", "lora"), ("controlnet", "controlnet"),
                                                ("vae", "vae"), ("embed", "embedding"), ("esrgan", "upscaler"))
                              if pat in name.lower()), "") or ("llm" if name.endswith(".gguf") else "other")
        dest = self.dir / guess / name
        need = (size or 0) + 200 * 1024 * 1024
        if size and shutil.disk_usage(self.dir.parent if not self.dir.exists() else self.dir).free < need:
            raise RuntimeError(f"No hay espacio: hacen falta {human_size(need)}")
        job = {"id": f"dl{int(time.time() * 1000)}", "name": name, "dest": self.rel(dest), "status": "descargando",
               "done": 0, "total": size or 0, "error": ""}
        self.jobs[job["id"]] = job

        def run():
            from codeforge import provision

            def progress(done, total):
                job.update(done=done, total=total or job["total"])
                self.on_event("model_download", dict(job))

            try:
                provision.download(url, dest, sha, size, progress=progress)
                job["status"] = "terminado"
                if kind and kind != detect(dest)["kind"]:
                    self.set_meta(self.rel(dest), kind=kind)
            except Exception as e:  # noqa: BLE001
                job.update(status="error", error=str(e)[:300])
            self.on_event("model_download", dict(job))

        if background:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()
            if job["status"] == "error":
                raise RuntimeError(job["error"])
        return job

    # ------------------------------------------------------------ generación de imágenes (stable-diffusion.cpp)
    def sd_binary(self) -> str | None:
        names = ["sd-cli.exe", "sd.exe"] if os.name == "nt" else ["sd-cli", "sd"]
        conf = self.cfg.get_path("image.sd_bin", "")
        cands = [str(self._abs(conf)) if conf else None] + [str(self.home / "bin" / n) for n in names] + \
                [shutil.which(n) for n in names]
        return next((c for c in cands if c and os.path.isfile(c)), None)

    def image_command(self, prompt: str, out: Path, negative: str = "", width: int = 0, height: int = 0,
                      steps: int = 0, cfg_scale: float = 0, seed: int = -1, sampler: str = "",
                      init_image: str = "", strength: float = 0.75, control_image: str = "",
                      control_strength: float = 0.9) -> list[str]:
        exe = self.sd_binary()
        if not exe:
            raise RuntimeError("No encuentro stable-diffusion.cpp (sd-cli). Descárgalo de "
                               "https://github.com/leejet/stable-diffusion.cpp/releases, ponlo en la carpeta bin/ "
                               "de CodeForge o indica su ruta en image.sd_bin")
        a = self.active()
        if not a["image"]:
            raise RuntimeError("No hay modelo de imagen activo: actívalo en Configuración → Modelos")
        model = self.find(a["image"])
        fam = model.get("family", "")
        standalone = model.get("standalone", True)
        if not standalone:  # sin codificadores de texto sd.cpp ignora el prompt y salen manchas o fractales
            need = {"Flux": ("vae", "clip_l", "t5xxl"), "SD3": ("vae", "clip_l", "clip_g")}.get(fam, ())
            if fam in ("SD 1.5", "SD2", "SDXL"):
                raise RuntimeError(f"{model['name']} solo trae la red de difusión de {fam}, sin codificador de texto "
                                   "ni VAE: usa el checkpoint completo (.safetensors de un solo fichero)")
            if need:
                missing = [r for r in need if not a[r]]
            else:
                missing = [] if a["vae"] and (a["clip_l"] or a["t5xxl"] or a["text_llm"]) else ["vae y un codificador de texto"]
            if missing:
                raise RuntimeError(f"{model['name']} ({fam or 'difusión sola'}) necesita también: {', '.join(missing)}. "
                                   "Actívalos en Configuración → Modelos; sin ellos el prompt se ignora")
        cmd = [exe, ("-m" if standalone else "--diffusion-model"), str(self._abs(a["image"]))]
        for role, flag in (("vae", "--vae"), ("clip_l", "--clip_l"), ("clip_g", "--clip_g"), ("t5xxl", "--t5xxl"),
                           ("text_llm", "--llm"), ("upscaler", "--upscale-model"), ("textual_inversion", "--embd-dir")):
            if a[role]:
                cmd += [flag, str(self._abs(a[role]))]
        loras = [x for x in a["lora"] if isinstance(x, dict) and x.get("path")]
        if loras:  # sd.cpp lee <lora:ruta_relativa:peso> dentro de --lora-model-dir
            paths = [self._abs(x["path"]) for x in loras]
            try:
                root = Path(os.path.commonpath([str(p.parent) for p in paths]))
            except ValueError:
                raise RuntimeError("Las LoRA activas están en unidades distintas: muévelas a la misma") from None
            cmd += ["--lora-model-dir", str(root)]
            tags = " ".join(f"<lora:{p.relative_to(root).with_suffix('').as_posix()}:{float(x.get('weight', 1)):g}>"
                            for p, x in zip(paths, loras))
            prompt = f"{prompt} {tags}"
        if a["controlnet"] and control_image:
            cmd += ["--control-net", str(self._abs(a["controlnet"])), "--control-image", control_image,
                    "--control-strength", str(control_strength)]
        native = NATIVE_RES.get(fam, 512)
        dflt = self.cfg.get_path("image", {}) or {}
        w = int(width or dflt.get("width") or native)
        h = int(height or dflt.get("height") or native)
        if w * h > native * native * 1.35:
            # muy por encima de su resolución de entrenamiento el modelo repite el motivo (imágenes «fractales»):
            # se genera a su tamaño y, si sd-cli lo permite, se amplía con un segundo pase (highres fix)
            k = (native * native / (w * h)) ** 0.5
            bw, bh = max(64, round(w * k / 64) * 64), max(64, round(h * k / 64) * 64)
            if self._sd_supports(exe, "--hires-width"):
                cmd += ["--hires", "--hires-width", str(w // 8 * 8), "--hires-height", str(h // 8 * 8)]
            w, h = bw, bh
        cmd += ["-p", prompt, "-W", str(w), "-H", str(h),
                "--steps", str(steps or dflt.get("steps") or (4 if "schnell" in model["name"].lower() else 20)),
                "--cfg-scale", str(cfg_scale or dflt.get("cfg_scale") or (1.0 if fam == "Flux" else 7.0)),
                "-s", str(seed), "-o", str(out)]
        if negative:
            cmd += ["-n", negative]
        if sampler or dflt.get("sampler"):
            cmd += ["--sampling-method", sampler or dflt.get("sampler")]
        if init_image:
            cmd += ["-i", init_image, "--strength", str(strength)]
        if dflt.get("threads"):
            cmd += ["-t", str(dflt["threads"])]
        return cmd + placement.sd_args(dflt)

    _sd_help: dict[str, str] = {}

    @classmethod
    def _sd_supports(cls, exe: str, flag: str) -> bool:
        if exe not in cls._sd_help:
            try:
                r = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=30, encoding="utf-8",
                                   errors="replace", cwd=os.path.dirname(exe) or None)
                cls._sd_help[exe] = r.stdout + r.stderr
            except (OSError, subprocess.SubprocessError):
                cls._sd_help[exe] = ""
        return flag in cls._sd_help[exe]

    def generate_image(self, prompt: str, out: Path, timeout: int = 3600, llm=None, **kw) -> dict:
        out.parent.mkdir(parents=True, exist_ok=True)
        original, prompt = prompt, english_prompt(prompt, llm)
        if kw.get("negative"):
            kw["negative"] = english_prompt(kw["negative"], llm)
        cmd = self.image_command(prompt, out, **kw)
        env = dict(os.environ)
        bindir = os.path.dirname(cmd[0])
        key = "PATH" if os.name == "nt" else "DYLD_LIBRARY_PATH" if sys.platform == "darwin" else "LD_LIBRARY_PATH"
        env[key] = bindir + os.pathsep + env.get(key, "")
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=bindir,
                           encoding="utf-8", errors="replace")
        try:  # registro completo para diagnosticar
            log = self.cfg.home / "data" / "sd-cli.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(" ".join(cmd) + "\n\n" + (r.stdout or "") + (r.stderr or ""), encoding="utf-8")
        except OSError:
            pass
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(f"stable-diffusion.cpp falló ({r.returncode}): {(r.stderr or r.stdout)[-800:]}")
        res = {"image": str(out), "seconds": round(time.time() - t0, 1), "command": " ".join(cmd[1:])}
        if prompt != original:
            res["prompt_en"] = prompt
        return res


# resolución de entrenamiento (lado del cuadrado) de cada familia
NATIVE_RES = {"SD 1.5": 512, "SD2": 768, "SDXL": 1024, "SD3": 1024, "Flux": 1024}

_ES_WORDS = {"de", "la", "el", "los", "las", "un", "una", "unos", "con", "del", "por", "para", "que", "y", "en", "al",
             "sobre", "muy", "sin", "bajo", "entre", "estilo", "foto", "imagen", "gato", "perro", "casa", "noche"}


def needs_translation(text: str) -> bool:
    """Los codificadores CLIP de SD solo entienden inglés: ¿parece español (u otro idioma con tildes)?"""
    words = re.findall(r"[a-záéíóúüñ]+", text.lower())
    return bool(re.search(r"[áéíóúñ¿¡]", text.lower())) or sum(w in _ES_WORDS for w in words) >= 2


def english_prompt(text: str, llm) -> str:
    """Traduce el prompt al inglés con el modelo de lenguaje local; si no hay modelo, lo deja como está."""
    if not text or llm is None or not needs_translation(text):
        return text
    try:
        out = llm.chat([{"role": "system", "content": "Translate the user's image description into a concise English "
                                                      "Stable Diffusion prompt. Keep every detail, style and LoRA tag "
                                                      "like <lora:x:0.8>. Reply with the prompt only."},
                        {"role": "user", "content": text}], temperature=0, max_tokens=300)
        out = out.strip().strip('"').splitlines()[0].strip() if out and out.strip() else ""
        return out or text
    except Exception:  # noqa: BLE001 - sin modelo de lenguaje: se usa el original
        return text


def restart_llm(cfg) -> dict:
    """Para llama-server (y el de embeddings) para que el próximo arranque use los modelos activos."""
    if cfg.get_path("llm.backend") not in ("server", "freellmapi"):
        return {"stopped": 0}
    port = int(str(cfg.get_path("llm.server_url")).rsplit(":", 1)[-1].split("/")[0])
    stopped = stop_llama_server(port) + stop_llama_server(port + 1)
    return {"stopped": stopped}


__all__ = ["ModelManager", "KINDS", "ROLES", "detect", "read_gguf", "read_safetensors", "restart_llm",
           "stop_llama_server", "human_size"]
