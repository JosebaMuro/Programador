"""1.5.1: lo que la app Android ajusta según el hardware llega a CodeForge (argumentos y data/hardware.json)."""
from __future__ import annotations

import json
import urllib.request

from codeforge.llm import ServerLLM


def test_extra_args_reach_llama_server(tmp_path, monkeypatch):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "m.gguf").write_bytes(b"GGUF")
    exe = tmp_path / "llama-server"
    exe.write_text("#!/bin/sh\n")
    llm = ServerLLM({"server_url": "http://127.0.0.1:9", "model_path": "models/m.gguf", "server_bin": str(exe),
                     "threads": 6, "n_gpu_layers": 0,
                     "extra_args": ["-tb", "6", "-np", "1", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]}, tmp_path)
    seen = []
    monkeypatch.setattr(llm, "healthy", lambda url=None: False)
    monkeypatch.setattr(llm, "_spawn", lambda cmd, *a: seen.append(cmd))
    llm.ensure_running()
    cmd = seen[0]
    assert cmd[cmd.index("-t") + 1] == "6" and cmd[-10:] == ["-tb", "6", "-np", "1", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]


def test_status_shows_android_hardware(tmp_path):
    from codeforge.webui.server import Runner, serve

    cfg = tmp_path / "config.yaml"
    cfg.write_text("llm:\n  backend: mock\n", encoding="utf-8")
    runner = Runner(cfg)
    httpd, _ = serve(str(cfg), "127.0.0.1", 0, runner=runner, block=False)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/api/status"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            assert json.loads(r.read())["hardware"] is None  # en PC no hay hardware.json
        (tmp_path / "data").mkdir(exist_ok=True)
        hw = {"platform": "android", "summary": "Snapdragon serie 8 · SM8650", "accelerator": "CPU i8mm · 6 hilos",
              "gpu": "Adreno (TM) 750", "npu": "Hexagon de Qualcomm"}
        (tmp_path / "data" / "hardware.json").write_text(json.dumps(hw), encoding="utf-8")
        with urllib.request.urlopen(url, timeout=10) as r:
            assert json.loads(r.read())["hardware"]["accelerator"] == "CPU i8mm · 6 hilos"
    finally:
        httpd.shutdown()


def test_placement_args():
    from codeforge import placement

    assert placement.llama_args({"n_gpu_layers": -1}) == ["-ngl", "-1"]
    llm = {"n_gpu_layers": -1, "placement": {"model": 20, "kv_cache": "ram", "moe": "ram", "vision": "ram",
                                             "embeddings": "vram"}}
    assert placement.llama_args(llm) == ["-ngl", "20", "--no-kv-offload", "--cpu-moe", "--no-mmproj-offload"]
    assert placement.llama_args({"placement": {"model": "vram", "moe": "12"}}) == ["-ngl", "999", "--n-cpu-moe", "12"]
    assert placement.llama_args({"placement": {"model": "ram", "kv_cache": "rubbish"}}) == ["-ngl", "0"]
    assert placement.embed_ngl(llm) == "999" and placement.embed_ngl({"n_gpu_layers": 0}) == "0"
    assert placement.sd_args({"placement": {"model": "ram", "text_encoders": "ram", "vae": "vram"}}) == \
        ["--offload-to-cpu", "--clip-on-cpu"]


def test_webui_saves_placement(tmp_path):
    import yaml
    from codeforge.webui.server import Runner, serve

    cfg = tmp_path / "config.yaml"
    cfg.write_text("llm:\n  backend: mock\n  n_gpu_layers: -1   # comentario\n", encoding="utf-8")
    runner = Runner(cfg)
    httpd, _ = serve(str(cfg), "127.0.0.1", 0, runner=runner, block=False)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    try:
        r = call("/api/placement")
        assert {c["key"]: c["value"] for c in r["components"]}["llm.placement.kv_cache"] == "auto"
        assert r["accel"] == "auto" and r["hardware"] is None
        call("/api/config", {"set": {"llm.placement": {"model": 24, "kv_cache": "ram", "moe": "auto", "vision": "auto",
                                                       "embeddings": "ram"},
                                     "image.placement": {"model": "ram", "text_encoders": "ram", "vae": "auto",
                                                         "controlnet": "auto"},
                                     "android.accel": "gpu"}})
        saved = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert saved["llm"]["placement"]["model"] == 24 and saved["image"]["placement"]["text_encoders"] == "ram"
        assert "# comentario" in cfg.read_text(encoding="utf-8")
        r = call("/api/placement")
        assert {c["key"]: c["value"] for c in r["components"]}["llm.placement.model"] == 24 and r["accel"] == "gpu"
    finally:
        httpd.shutdown()


def _cpuinfo(parts, impl="0x41"):
    return "".join(f"processor\t: {i}\nCPU implementer\t: {impl}\nCPU part\t: {p}\n\n" for i, p in enumerate(parts))


def test_fast_cores_snapdragon8_family():
    from codeforge.hardware import fast_cores
    # 8 Gen 3: 2×A520 + 5×A720 + X4 (con cpu_capacity)
    assert fast_cores(_cpuinfo(["0xd80"] * 2 + ["0xd81"] * 5 + ["0xd82"]), [280, 280, 850, 850, 850, 900, 900, 1024],
                      [2265600] * 2 + [2956800] * 3 + [3148800] * 2 + [3302400]) == [2, 3, 4, 5, 6, 7]
    # 8 Gen 2 sin cpu_capacity: 3×A510 fuera
    assert fast_cores(_cpuinfo(["0xd46"] * 3 + ["0xd4d"] * 2 + ["0xd47"] * 2 + ["0xd4e"]), [],
                      [2016000] * 3 + [2803200] * 4 + [3187200]) == [3, 4, 5, 6, 7]
    # 8 Gen 1 solo con frecuencias
    assert fast_cores("", [], [1785600] * 4 + [2496000] * 3 + [2995200]) == [4, 5, 6, 7]
    # 8 Elite (Oryon, sin núcleos pequeños): todos
    assert fast_cores(_cpuinfo(["0x001"] * 8, impl="0x51"), [800] * 6 + [1024] * 2,
                      [3532800] * 6 + [4320000] * 2) == list(range(8))


def test_extra_args_list_written_to_yaml():
    from codeforge.webui.server import set_yaml_values
    import yaml
    out = set_yaml_values("llm:\n  threads: 0\n", {"llm.extra_args": ["-C", "0xf0", "-np", "1"]})
    assert yaml.safe_load(out)["llm"]["extra_args"] == ["-C", "0xf0", "-np", "1"]
