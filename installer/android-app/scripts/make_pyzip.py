"""python312.zip (biblioteca estándar, solo .pyc) y site-packages.zip (dependencias puras) para la APK.

  python3.12 make_pyzip.py STDLIB_DIR WHEELS_DIR PYYAML_SDIST OUT_DIR
Debe ejecutarse con Python 3.12 (el mismo bytecode que el Python de la APK).
"""
import compileall
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

assert sys.version_info[:2] == (3, 12), "usa python3.12"
stdlib, wheels, pyyaml, out = map(Path, sys.argv[1:5])
DROP = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages", "__pycache__",
        "unittest/test"}
out.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td) / "lib"
    shutil.copytree(stdlib, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.exe", "*.so"))
    for d in DROP:
        shutil.rmtree(tmp / d, ignore_errors=True)
    for f in ("turtle.py", "this.py", "antigravity.py"):
        (tmp / f).unlink(missing_ok=True)
    compileall.compile_dir(tmp, quiet=1, legacy=True, optimize=0, workers=1)
    with zipfile.ZipFile(out / "python312.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(tmp.rglob("*")):
            if p.is_file() and p.suffix != ".py":
                z.write(p, p.relative_to(tmp).as_posix())

    site = Path(td) / "site"
    site.mkdir()
    for w in sorted(wheels.glob("*.whl")):
        with zipfile.ZipFile(w) as z:
            z.extractall(site)
    with tarfile.open(pyyaml) as t:
        top = t.getnames()[0].split("/")[0]
        t.extractall(Path(td), filter="data")
    shutil.copytree(Path(td) / top / "lib" / "yaml", site / "yaml")
    (site / "sitecustomize.py").write_text(
        '"""APK de Android: el Python incluido es un Python de Linux (musl); se le indica que está en Android para que\n'
        'subprocess use /system/bin/sh."""\nimport os\nimport sys\n\n'
        'if os.environ.get("ANDROID_ROOT") and not hasattr(sys, "getandroidapilevel"):\n'
        '    sys.getandroidapilevel = lambda: 24\n', encoding="utf-8")
    for d in list(site.glob("*.dist-info")):
        for f in d.iterdir():
            if f.name not in ("METADATA", "LICENSE", "LICENSE.txt", "licenses", "entry_points.txt"):
                shutil.rmtree(f) if f.is_dir() else f.unlink()
    with zipfile.ZipFile(out / "site-packages.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(site.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                z.write(p, p.relative_to(site).as_posix())
for f in ("python312.zip", "site-packages.zip"):
    print(f, round((out / f).stat().st_size / 1e6, 1), "MB")
