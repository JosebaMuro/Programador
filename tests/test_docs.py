"""La documentación debe coincidir con el código."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _leaf_keys(d: dict, prefix: str = "") -> list[str]:
    out = []
    for k, v in d.items():
        if isinstance(v, dict):
            out += _leaf_keys(v, f"{prefix}{k}.")
        else:
            out.append(prefix + k)
    return out


def test_every_config_key_is_documented():
    from codeforge.config import DEFAULTS

    text = (DOCS / "CONFIGURACION.md").read_text(encoding="utf-8")
    missing = [k for k in _leaf_keys(DEFAULTS) if f"`{k.split('.')[-1]}`" not in text]
    assert not missing, f"Claves sin documentar en CONFIGURACION.md: {missing}"


def test_every_cli_command_is_documented():
    from codeforge.__main__ import main  # noqa: F401  (el módulo importa)

    help_text = subprocess.run([sys.executable, "-m", "codeforge", "--help"], capture_output=True, text=True,
                               cwd=ROOT).stdout
    cmds = re.search(r"\{([a-z,]+)\}", help_text).group(1).split(",")
    guide = (DOCS / "GUIA_DE_USO.md").read_text(encoding="utf-8")
    missing = [c for c in cmds if not re.search(rf"`{c}[ `]", guide)]
    assert not missing, f"Comandos sin documentar en GUIA_DE_USO.md: {missing}"


def test_internal_links_resolve():
    broken = []
    for md in [ROOT / "README.md", *DOCS.glob("*.md")]:
        for target in re.findall(r"\]\(([^)#]+\.md)(?:#[^)]*)?\)", md.read_text(encoding="utf-8")):
            if target.startswith("http"):
                continue
            if not (md.parent / target).resolve().exists():
                broken.append(f"{md.name} -> {target}")
    assert not broken, f"Enlaces rotos: {broken}"


def test_tools_reference_is_current(tmp_path):
    ref = (DOCS / "HERRAMIENTAS_REFERENCIA.md").read_text(encoding="utf-8")
    from codeforge.tools.base import ToolRegistry

    reg = ToolRegistry(tmp_path).load_all()
    missing = [n for n in reg.tools if f"### `{n}`" not in ref]
    assert not missing, f"Regenera la referencia (python scripts/gen_tools_doc.py): faltan {missing}"
    assert f"**{len(reg.tools)} herramientas**" in ref
    for doc in ("HERRAMIENTAS.md", "INDICE.md"):
        assert str(len(reg.tools)) in (DOCS / doc).read_text(encoding="utf-8"), doc


def test_themes_documented():
    import json

    text = (DOCS / "TEMAS.md").read_text(encoding="utf-8")
    for f in (ROOT / "codeforge" / "webui" / "themes").glob("*.json"):
        label = json.loads(f.read_text(encoding="utf-8"))["label"]
        assert f"**{label}**" in text, f"Tema sin documentar: {label}"
