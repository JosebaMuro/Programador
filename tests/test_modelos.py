"""1.5: gestor de modelos (detección por cabecera, papeles activos, LoRA, ControlNet, imagen y WebUI)."""
from __future__ import annotations

import json
import os
import struct
import sys
import textwrap
import urllib.request
from pathlib import Path

import pytest
import yaml

from codeforge.config import Config
from codeforge.models import ModelManager, detect


def _s(x: str) -> bytes:
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def gguf(path: Path, meta: dict, tensors=(("token_embd.weight", (8, 8)),)) -> Path:
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(meta))
    for k, v in meta.items():
        out += _s(k)
        if isinstance(v, str):
            out += struct.pack("<I", 8) + _s(v)
        elif isinstance(v, list):  # array de cadenas
            out += struct.pack("<IIQ", 9, 8, len(v)) + b"".join(_s(x) for x in v)
        else:
            out += struct.pack("<II", 4, v)
    for name, dims in tensors:
        out += _s(name) + struct.pack("<I", len(dims)) + struct.pack(f"<{len(dims)}Q", *dims) + struct.pack("<IQ", 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out + b"\0" * 64)
    return path


def safet(path: Path, keys: list[str], meta: dict | None = None) -> Path:
    head = {k: {"dtype": "F16", "shape": [4, 4], "data_offsets": [0, 32]} for k in keys}
    if meta:
        head["__metadata__"] = meta
    h = json.dumps(head).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<Q", len(h)) + h + b"\0" * 32)
    return path


@pytest.fixture
def home(tmp_path):
    m = tmp_path / "models"
    gguf(m / "Qwen2-VL-7B-Instruct-Q4_K_M.gguf", {"general.architecture": "qwen2vl", "general.name": "Qwen2 VL",
                                                   "general.file_type": 15, "qwen2vl.context_length": 4096,
                                                   "tokenizer.ggml.tokens": [f"t{i}" for i in range(40)]})
    gguf(m / "mmproj-Qwen2-VL-7B-Instruct-f16.gguf", {"general.architecture": "clip", "general.type": "mmproj"})
    gguf(m / "otro" / "nomic-embed-text-v1.5.Q8_0.gguf", {"general.architecture": "nomic-bert",
                                                          "nomic-bert.pooling_type": 1})
    gguf(m / "lora" / "estilo-llm.gguf", {"general.architecture": "llama", "general.type": "adapter",
                                          "adapter.type": "lora"})
    safet(m / "image" / "juggernautXL.safetensors", ["model.diffusion_model.input_blocks.0.0.weight",
                                                      "conditioner.embedders.1.model.ln_final.weight",
                                                      "first_stage_model.decoder.conv_in.weight"])
    safet(m / "image" / "flux1-dev.safetensors", ["double_blocks.0.img_attn.qkv.weight", "single_blocks.0.linear1.weight"])
    safet(m / "lora" / "personajes" / "pixel-art.safetensors",
          ["lora_unet_input_blocks_4_1_proj_in.lora_down.weight", "lora_te2_text_model_encoder.alpha"])
    safet(m / "lora" / "acuarela.safetensors", ["lora_unet_down_blocks_0_attentions_0_proj_in.lora_up.weight"])
    safet(m / "cn" / "control_canny.safetensors", ["control_model.input_hint_block.0.weight",
                                                   "control_model.input_blocks.0.0.weight"])
    safet(m / "vae" / "sdxl_vae.safetensors", ["encoder.conv_in.weight", "decoder.conv_in.weight"])
    safet(m / "4x-UltraSharp.safetensors", ["model.0.weight", "model.1.sub.0.RDB1.conv1.0.weight"])
    safet(m / "emb" / "easynegative.safetensors", ["emb_params"])
    safet(m / "t5xxl_fp8.safetensors", ["encoder.block.0.layer.0.SelfAttention.q.weight", "shared.weight"])
    ext = tmp_path / "ComfyUI" / "models"
    (ext / "loras").mkdir(parents=True)
    (ext / "loras" / "viejo.ckpt").write_bytes(b"PK\x03\x04" + b"\0" * 64)
    (m / "model.json").write_text(json.dumps({"weights": "x.gguf", "mmproj": "", "ctx": 8192}))
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(textwrap.dedent(f"""\
        llm:
          backend: mock
          model_path: models/x.gguf
          mmproj_path: ""
          n_ctx: 16384
        models:
          dir: models
          extra_dirs: [{ext}]
        image:
          model: ""
          loras: []
        workspace: {{root: {tmp_path / 'ws'}}}
        memory: {{db: {tmp_path / 'mem.db'}}}
        tools: {{user_dir: {tmp_path / 'plugins'}}}
        sandbox: {{mode: local}}
        """), encoding="utf-8")
    return tmp_path


def _mm(home):
    return ModelManager(Config.load(home / "config.yaml"), home / "config.yaml")


def test_detects_every_kind(home):
    by = {m["name"]: m for m in _mm(home).scan()}
    want = {"Qwen2-VL-7B-Instruct-Q4_K_M.gguf": "llm", "mmproj-Qwen2-VL-7B-Instruct-f16.gguf": "vision",
            "nomic-embed-text-v1.5.Q8_0.gguf": "embedding", "estilo-llm.gguf": "lora",
            "juggernautXL.safetensors": "image", "flux1-dev.safetensors": "image", "pixel-art.safetensors": "lora",
            "acuarela.safetensors": "lora", "control_canny.safetensors": "controlnet", "sdxl_vae.safetensors": "vae",
            "4x-UltraSharp.safetensors": "upscaler", "easynegative.safetensors": "textual_inversion",
            "t5xxl_fp8.safetensors": "text_encoder", "viejo.ckpt": "lora"}
    assert {n: by[n]["kind"] for n in want} == want
    q = by["Qwen2-VL-7B-Instruct-Q4_K_M.gguf"]
    assert (q["quant"], q["context"], q["arch"]) == ("Q4_K_M", 4096, "qwen2vl")
    assert by["juggernautXL.safetensors"]["family"] == "SDXL" and by["juggernautXL.safetensors"]["standalone"]
    assert by["flux1-dev.safetensors"]["family"] == "Flux" and not by["flux1-dev.safetensors"]["standalone"]
    assert by["pixel-art.safetensors"]["family"] == "SDXL" and by["control_canny.safetensors"]["family"] == "SD 1.5"
    assert by["t5xxl_fp8.safetensors"]["role_hint"] == "t5xxl"
    assert by["viejo.ckpt"]["warnings"] and not by["viejo.ckpt"]["managed"]
    assert detect(home / "models" / "lora" / "estilo-llm.gguf")["role_hint"] == "llm_lora"


def test_activate_roles_and_manage(home):
    mm = _mm(home)
    r = mm.activate("Qwen2-VL-7B-Instruct-Q4_K_M.gguf")
    assert r["role"] == "llm" and r["restart"]
    cfg = yaml.safe_load((home / "config.yaml").read_text())
    assert cfg["llm"]["model_path"] == "models/Qwen2-VL-7B-Instruct-Q4_K_M.gguf"
    assert cfg["llm"]["mmproj_path"] == "models/mmproj-Qwen2-VL-7B-Instruct-f16.gguf"  # emparejado solo
    assert cfg["llm"]["n_ctx"] == 4096  # limitado al máximo del modelo
    assert json.loads((home / "models" / "model.json").read_text())["weights"] == "Qwen2-VL-7B-Instruct-Q4_K_M.gguf"
    mm = _mm(home)
    mm.activate("nomic-embed-text-v1.5.Q8_0.gguf")
    mm.activate("estilo-llm.gguf")
    mm.activate("juggernautXL.safetensors")
    mm.activate("pixel-art.safetensors", weight=0.8)
    mm.activate("acuarela.safetensors", weight=0.5)
    mm.activate("control_canny.safetensors")
    mm.activate("t5xxl_fp8.safetensors")
    mm.activate("easynegative.safetensors")
    a = _mm(home).active()
    assert a["embedding"].endswith("nomic-embed-text-v1.5.Q8_0.gguf") and a["llm_lora"] == ["models/lora/estilo-llm.gguf"]
    assert [x["weight"] for x in a["lora"]] == [0.8, 0.5] and a["t5xxl"].endswith("t5xxl_fp8.safetensors")
    assert a["textual_inversion"] == "models/emb"
    mm = _mm(home)
    mm.set_lora_weight("models/lora/acuarela.safetensors", 0.3)
    mm.deactivate("lora", "models/lora/acuarela.safetensors")
    assert [x["weight"] for x in _mm(home).active()["lora"]] == [0.8]
    mm = _mm(home)
    mm.set_meta("4x-UltraSharp.safetensors", kind="other", alias="Escalado nítido", notes="x4")
    m = mm.find("4x-UltraSharp.safetensors")
    assert (m["kind"], m["detected"], m["alias"]) == ("other", "upscaler", "Escalado nítido")
    with pytest.raises(RuntimeError):
        mm.delete("juggernautXL.safetensors")  # activo
    with pytest.raises(PermissionError):
        mm.delete("viejo.ckpt")  # carpeta externa
    assert mm.delete("sdxl_vae.safetensors")["ok"] and not (home / "models" / "vae" / "sdxl_vae.safetensors").exists()
    yaml.safe_load((home / "config.yaml").read_text())  # sigue siendo YAML válido


@pytest.mark.skipif(os.name == "nt", reason="sd-cli falso como script de shell")
def test_image_command_and_generation(home):
    fake = home / "bin" / "sd-cli"
    fake.parent.mkdir()
    fake.write_text(f"#!{sys.executable}\nimport sys, json\na = sys.argv[1:]\n"
                    "open(a[a.index('-o') + 1], 'wb').write(b'\\x89PNG fake')\n"
                    "open(a[a.index('-o') + 1] + '.json', 'w').write(json.dumps(a))\n")
    fake.chmod(0o755)
    mm = _mm(home)
    for name, w in (("flux1-dev.safetensors", 1), ("pixel-art.safetensors", 0.8), ("acuarela.safetensors", 0.5),
                    ("control_canny.safetensors", 1), ("t5xxl_fp8.safetensors", 1)):
        mm.activate(name, weight=w)
    mm = _mm(home)
    out = home / "ws" / "a.png"
    with pytest.raises(RuntimeError, match="vae, clip_l"):  # sin codificadores el prompt se ignoraría
        mm.image_command("un gato", out)
    safet(home / "models" / "clip_l.safetensors", ["text_model.encoder.layers.0.mlp.fc1.weight"])
    mm.scan()
    mm.activate("sdxl_vae.safetensors")
    mm.activate("clip_l.safetensors", "clip_l")
    mm = _mm(home)
    cmd = mm.image_command("un gato", out, control_image="guia.png")
    assert cmd[0] == str(fake) and cmd[1] == "--diffusion-model"  # Flux sin VAE: solo la red de difusión
    assert cmd[cmd.index("--t5xxl") + 1].endswith("t5xxl_fp8.safetensors")
    assert cmd[cmd.index("--lora-model-dir") + 1] == str(home / "models" / "lora")
    prompt = cmd[cmd.index("-p") + 1]
    assert "<lora:personajes/pixel-art:0.8>" in prompt and "<lora:acuarela:0.5>" in prompt
    assert cmd[cmd.index("--control-image") + 1] == "guia.png" and cmd[cmd.index("--cfg-scale") + 1] == "1.0"
    assert "--control-net" not in mm.image_command("x", out)  # sin imagen guía no se usa ControlNet
    r = mm.generate_image("un gato", out)
    assert out.read_bytes().startswith(b"\x89PNG") and r["seconds"] >= 0 and "prompt_en" not in r

    class Translator:  # el modelo de lenguaje traduce el prompt (CLIP solo entiende inglés)
        def chat(self, messages, **kw):
            return "a cat on a roof at night"

    r = mm.generate_image("un gato en un tejado de noche", out, llm=Translator())
    sent = json.loads((out.parent / "a.png.json").read_text())
    assert r["prompt_en"] == "a cat on a roof at night" and sent[sent.index("-p") + 1].startswith("a cat on a roof")
    assert (home / "data" / "sd-cli.log").exists()

    # SDXL completo: muy por encima de 1024² se genera a 1024² y se amplía (sin --hires si sd-cli no lo admite)
    mm.activate("juggernautXL.safetensors")
    mm = _mm(home)
    cmd = mm.image_command("a cat", out, width=2048, height=1536)
    assert cmd[1] == "-m" and int(cmd[cmd.index("-W") + 1]) * int(cmd[cmd.index("-H") + 1]) <= 1024 * 1024 * 1.1
    assert cmd[cmd.index("-W") + 1] == "1152" and "--hires" not in cmd
    assert mm.image_command("a cat", out)[mm.image_command("a cat", out).index("-W") + 1] == "1024"


def test_needs_translation():
    from codeforge.models import needs_translation

    assert needs_translation("un gato naranja sobre la mesa") and needs_translation("pájaro")
    assert not needs_translation("a red fox in the snow, watercolor") and not needs_translation("cyberpunk city")


def test_webui_models_api(home):
    from codeforge.webui.server import Runner, serve

    runner = Runner(home / "config.yaml")
    httpd, _ = serve(str(home / "config.yaml"), "127.0.0.1", 0, runner=runner, block=False)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    try:
        r = call("/api/models")
        assert r["summary"]["count"] == 14 and r["summary"]["by_kind"]["lora"]["count"] == 4
        r = call("/api/models", {"action": "activate", "path": "models/lora/acuarela.safetensors", "weight": 0.7})
        assert r["active"]["lora"] == [{"path": "models/lora/acuarela.safetensors", "weight": 0.7}]
        call("/api/models", {"action": "meta", "path": "models/image/flux1-dev.safetensors", "alias": "Flux"})
        assert [m for m in call("/api/models")["models"] if m["alias"] == "Flux"][0]["active"] == []
        call("/api/models", {"action": "deactivate", "role": "lora"})
        assert call("/api/config")["effective"]["image"]["loras"] == []
    finally:
        httpd.shutdown()
