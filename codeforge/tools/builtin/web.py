"""Web: búsqueda, lectura de páginas, descargas y navegador automatizado (Playwright).

Búsqueda: usa una instancia local de SearXNG si ``web.searxng_url`` está
configurado (100 % autoalojado); si no, DuckDuckGo HTML.
"""
from __future__ import annotations

import html as htmlmod
import os
import re
import time
import urllib.parse

from codeforge.tools.base import ToolResult, tool


def _session(ctx):
    import requests

    s = ctx.extras.get("http")
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = ctx.cfg.get_path("web.user_agent")
        ctx.extras["http"] = s
    return s


def html_to_text(html: str) -> str:
    try:
        from bs4 import BeautifulSoup  # type: ignore

        soup = BeautifulSoup(html, "html.parser")
        for t in soup(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
            t.decompose()
        main = soup.find("main") or soup.find("article") or soup.body or soup
        text = main.get_text("\n")
    except ImportError:
        text = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
        text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h\d>|</li>", "\n", text)
        text = htmlmod.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


@tool("web_search", "Busca en internet y devuelve título, URL y resumen de los resultados",
      params={"query": {"type": "string"}, "n": {"type": "integer"}}, required=["query"])
def web_search(ctx, query, n=8):
    s = _session(ctx)
    timeout = ctx.cfg.get_path("web.timeout", 25)
    searx = ctx.cfg.get_path("web.searxng_url")
    results = []
    if searx:
        r = s.get(searx.rstrip("/") + "/search", params={"q": query, "format": "json"}, timeout=timeout)
        r.raise_for_status()
        for it in r.json().get("results", [])[:n]:
            results.append({"title": it.get("title"), "url": it.get("url"), "snippet": it.get("content", "")[:300]})
    else:
        r = s.post("https://html.duckduckgo.com/html/", data={"q": query}, timeout=timeout)
        r.raise_for_status()
        blocks = re.findall(r'(?s)<a rel="nofollow" class="result__a" href="(.*?)">(.*?)</a>.*?'
                            r'class="result__snippet"[^>]*>(.*?)</a>', r.text)
        for href, title, snip in blocks[:n]:
            if "uddg=" in href:
                href = urllib.parse.unquote(href.split("uddg=")[1].split("&")[0])
            clean = lambda x: htmlmod.unescape(re.sub(r"<[^>]+>", "", x)).strip()  # noqa: E731
            results.append({"title": clean(title), "url": href, "snippet": clean(snip)})
    return results or "Sin resultados"


@tool("fetch_url", "Descarga una página web y devuelve su texto legible (o JSON/crudo)",
      params={"url": {"type": "string"}, "raw": {"type": "boolean"},
              "max_chars": {"type": "integer"}}, required=["url"])
def fetch_url(ctx, url, raw=False, max_chars=20000):
    r = _session(ctx).get(url, timeout=ctx.cfg.get_path("web.timeout", 25))
    r.raise_for_status()
    ctype = r.headers.get("content-type", "")
    if raw or "json" in ctype or "text/plain" in ctype:
        return r.text[:max_chars]
    return html_to_text(r.text)[:max_chars]


@tool("download_file", "Descarga un fichero de una URL al workspace",
      params={"url": {"type": "string"}, "dest": {"type": "string", "description": "ruta en el workspace"}},
      required=["url", "dest"])
def download_file(ctx, url, dest):
    p = ctx.policy.check_path(dest, write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    with _session(ctx).get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        size = 0
        with open(p, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
                size += len(chunk)
    return f"Descargado {url} -> {p} ({size / 1e6:.2f} MB)"


# ------------------------------------------------------------------ navegador
class Browser:
    def __init__(self, headless: bool):
        from playwright.sync_api import sync_playwright  # type: ignore

        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=headless)
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 860})

    def close(self):
        try:
            self.browser.close()
            self.pw.stop()
        except Exception:
            pass


def _browser(ctx) -> Browser:
    b = ctx.extras.get("browser")
    if b is None:
        portable = ctx.cfg.home / "data" / "browsers"
        if portable.is_dir():  # Chromium instalado dentro de la carpeta portable
            os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(portable))
        try:
            b = Browser(headless=ctx.cfg.get_path("web.headless", True))
        except ImportError as e:
            raise RuntimeError("Playwright no instalado: pip install playwright && playwright install chromium") from e
        ctx.extras["browser"] = b
        ctx.cleanup.append(b.close)
    return b


@tool("browser", "Controla un navegador Chromium: action=open|click|type|press|scroll|text|screenshot|eval|back|links. "
                 "Para click/type usa 'selector' CSS o 'text' visible. Devuelve captura para visión cuando procede",
      params={"action": {"type": "string"}, "url": {"type": "string"}, "selector": {"type": "string"},
              "text": {"type": "string"}, "value": {"type": "string", "description": "texto a escribir / tecla / js"}},
      required=["action"])
def browser(ctx, action, url=None, selector=None, text=None, value=None):
    b = _browser(ctx)
    pg = b.page
    shots = ctx.workspace / ".codeforge" / "shots"
    shots.mkdir(parents=True, exist_ok=True)

    def target():
        if selector:
            return pg.locator(selector).first
        if text:
            return pg.get_by_text(text, exact=False).first
        raise ValueError("Indica 'selector' o 'text'")

    if action == "open":
        pg.goto(url, wait_until="domcontentloaded", timeout=45000)
    elif action == "click":
        target().click(timeout=15000)
    elif action == "type":
        target().fill(value or "", timeout=15000)
    elif action == "press":
        pg.keyboard.press(value or "Enter")
    elif action == "scroll":
        pg.mouse.wheel(0, int(value or 800))
    elif action == "back":
        pg.go_back()
    elif action == "eval":
        return str(pg.evaluate(value))[:10000]
    elif action == "links":
        return pg.eval_on_selector_all("a[href]", "els => els.slice(0,150).map(e => [e.innerText.trim().slice(0,80), e.href])")
    elif action == "text":
        return f"{pg.title()} — {pg.url}\n\n" + html_to_text(pg.content())[:20000]
    elif action != "screenshot":
        return ToolResult(False, error=f"Acción desconocida: {action}")
    time.sleep(0.6)
    shot = shots / f"web_{int(time.time() * 1000)}.png"
    pg.screenshot(path=str(shot))
    summary = f"{pg.title()} — {pg.url}\n" + html_to_text(pg.content())[:2500]
    return ToolResult(True, summary, images=[str(shot)])
