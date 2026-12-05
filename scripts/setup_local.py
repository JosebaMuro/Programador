"""Compatibilidad: equivale a `codeforge setup` (llama.cpp + modelo adecuados al hardware).

  python scripts/setup_local.py [--llama] [--model] [--repo R] [--quant Q] [--variant V] …
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from codeforge.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["--config", str(ROOT / "config.yaml"), "setup", *sys.argv[1:]]))
