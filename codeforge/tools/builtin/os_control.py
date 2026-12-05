"""Control del sistema operativo anfitrión: pantalla, ratón, teclado, apps y procesos.

Todas las herramientas tienen scope=host: pasan por la política de seguridad
(en modo "ask" se pide confirmación la primera vez por herramienta y sesión).
Dependencias opcionales: mss, pyautogui, pillow, psutil, pyperclip.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

from codeforge.tools.base import ToolResult, tool


def take_screenshot(ctx, grid: bool = True, region: list[int] | None = None) -> tuple[Path, tuple[int, int]]:
    """Captura la pantalla; con grid=True dibuja una rejilla con coordenadas para que el
    modelo de visión pueda devolver posiciones precisas."""
    out = ctx.workspace / ".codeforge" / "shots" / f"screen_{int(time.time() * 1000)}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image  # type: ignore

    try:
        import mss  # type: ignore

        with mss.mss() as sct:
            mon = sct.monitors[1]
            if region:
                mon = {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.rgb)
    except Exception:
        import pyautogui  # type: ignore

        img = pyautogui.screenshot(region=tuple(region) if region else None)
    size = img.size
    if grid:
        from PIL import ImageDraw

        d = ImageDraw.Draw(img)
        step = 100
        for x in range(0, size[0], step):
            d.line([(x, 0), (x, size[1])], fill=(255, 0, 255), width=1)
            d.text((x + 2, 2), str(x), fill=(255, 0, 255))
        for y in range(0, size[1], step):
            d.line([(0, y), (size[0], y)], fill=(255, 0, 255), width=1)
            d.text((2, y + 2), str(y), fill=(255, 0, 255))
    max_w = 1600
    if size[0] > max_w:  # reduce para el modelo, conservando tamaño real
        img = img.resize((max_w, int(size[1] * max_w / size[0])))
    img.save(out)
    return out, size


def _gui():
    import pyautogui  # type: ignore

    pyautogui.FAILSAFE = True  # mover el ratón a una esquina aborta
    pyautogui.PAUSE = 0.15
    return pyautogui


@tool("screenshot", "Captura la pantalla del anfitrión (con rejilla de coordenadas) para analizarla con visión",
      params={"grid": {"type": "boolean"}, "region": {"type": "array", "description": "[x,y,ancho,alto]"}},
      scope="host", tags=["vision"])
def screenshot(ctx, grid=True, region=None):
    path, size = take_screenshot(ctx, grid, region)
    return ToolResult(True, f"Pantalla {size[0]}x{size[1]} capturada", images=[str(path)])


@tool("mouse", "Ratón: action=click|double|right|move|drag|scroll en coordenadas reales de pantalla",
      params={"action": {"type": "string"}, "x": {"type": "integer"}, "y": {"type": "integer"},
              "x2": {"type": "integer"}, "y2": {"type": "integer"}, "amount": {"type": "integer"}},
      required=["action"], scope="host")
def mouse(ctx, action, x=None, y=None, x2=None, y2=None, amount=0):
    g = _gui()
    if action == "click":
        g.click(x, y)
    elif action == "double":
        g.doubleClick(x, y)
    elif action == "right":
        g.rightClick(x, y)
    elif action == "move":
        g.moveTo(x, y, duration=0.2)
    elif action == "drag":
        g.moveTo(x, y)
        g.dragTo(x2, y2, duration=0.4)
    elif action == "scroll":
        g.scroll(amount or -500, x=x, y=y)
    else:
        return ToolResult(False, error=f"Acción de ratón desconocida: {action}")
    return f"Ratón {action} en ({x},{y})"


@tool("keyboard", "Teclado: escribe 'text' o pulsa 'keys' (combinación, p.ej. ['ctrl','s'])",
      params={"text": {"type": "string"}, "keys": {"type": "array"}}, scope="host")
def keyboard(ctx, text=None, keys=None):
    g = _gui()
    if text:
        try:
            import pyperclip  # type: ignore  # soporta acentos/unicode vía portapapeles

            pyperclip.copy(text)
            g.hotkey("command" if sys.platform == "darwin" else "ctrl", "v")
        except Exception:
            g.write(text, interval=0.01)
    if keys:
        g.hotkey(*keys)
    return "Teclado OK"


@tool("open_app", "Abre una aplicación, fichero o URL con el programa predeterminado del sistema",
      params={"target": {"type": "string"}}, required=["target"], scope="host")
def open_app(ctx, target):
    if sys.platform == "win32":
        os.startfile(target)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target] if os.path.exists(target) or "://" in target else ["open", "-a", target])
    else:
        exe = shutil.which(target)
        subprocess.Popen([exe] if exe else ["xdg-open", target], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    return f"Abierto: {target}"


@tool("processes", "Lista procesos (filtro opcional) o termina uno con action=kill y pid",
      params={"action": {"type": "string", "enum": ["list", "kill"]}, "filter": {"type": "string"},
              "pid": {"type": "integer"}}, scope="host")
def processes(ctx, action="list", filter=None, pid=None):
    import psutil  # type: ignore

    if action == "kill":
        p = psutil.Process(pid)
        name = p.name()
        p.terminate()
        return f"Terminado {pid} ({name})"
    rows = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
        n = p.info["name"] or ""
        if filter and filter.lower() not in n.lower():
            continue
        mem = p.info["memory_info"].rss / 1e6 if p.info["memory_info"] else 0
        rows.append((mem, f"{p.info['pid']:>7} {n[:40]:<40} {mem:8.1f} MB"))
    rows.sort(reverse=True)
    return "\n".join(r for _, r in rows[:60])


@tool("system_info", "Información del sistema anfitrión: SO, CPU, RAM, disco, GPU, Python",
      scope="workspace")
def system_info(ctx):
    info = {"os": f"{platform.system()} {platform.release()}", "machine": platform.machine(),
            "python": sys.version.split()[0], "cpu_count": os.cpu_count()}
    try:
        import psutil  # type: ignore

        info["ram_gb"] = round(psutil.virtual_memory().total / 1e9, 1)
        info["ram_free_gb"] = round(psutil.virtual_memory().available / 1e9, 1)
        info["disk_free_gb"] = round(psutil.disk_usage(str(ctx.workspace)).free / 1e9, 1)
    except ImportError:
        pass
    if shutil.which("nvidia-smi"):
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                           capture_output=True, text=True)
        info["gpu"] = r.stdout.strip()
    info["tools_available"] = {t: bool(shutil.which(t)) for t in
                               ("git", "docker", "node", "npm", "gcc", "cmake", "java", "adb", "gradle")}
    return info


@tool("clipboard", "Lee (sin 'text') o escribe el portapapeles del anfitrión",
      params={"text": {"type": "string"}}, scope="host")
def clipboard(ctx, text=None):
    import pyperclip  # type: ignore

    if text is None:
        return pyperclip.paste()
    pyperclip.copy(text)
    return "Copiado al portapapeles"
