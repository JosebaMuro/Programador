"""Biblioteca IA · documentos, ficheros y guía de librerías de IA en Python (8 herramientas)."""
from __future__ import annotations

import hashlib
import re
import zipfile
from html.parser import HTMLParser

from codeforge.tools.aikit import load_text
from codeforge.tools.base import ToolResult, tool

T = ["ia", "documentos"]
TXT = {"text": {"type": "string"}, "path": {"type": "string", "description": "fichero del workspace"}}


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "template"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "pre", "table",
             "blockquote", "hr", "ul", "ol", "header", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.links, self._href = [], 0, [], None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        if tag == "li":
            self.out.append("• ")
        if tag == "a":
            self._href = dict(attrs).get("href")
        if tag in ("h1", "h2", "h3"):
            self.out.append("#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        if tag == "a":
            self._href = None

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)
            if self._href and data.strip():
                self.links.append({"text": data.strip()[:100], "href": self._href})


@tool("html_to_text", "Convierte HTML en texto limpio legible (sin scripts ni estilos) y extrae sus enlaces",
      params={**TXT, "links": {"type": "boolean"}}, tags=T)
def html_to_text(ctx, text=None, path=None, links=False):
    p = _Text()
    p.feed(load_text(ctx, text, path))
    txt = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.out))
    txt = re.sub(r"\n\s*\n\s*", "\n\n", txt).strip()
    return {"text": txt, "links": p.links[:300]} if links else txt


def _slug(s):
    return re.sub(r"[^\w\- ]", "", s.lower()).strip().replace(" ", "-")


@tool("markdown_toc", "Genera el índice (tabla de contenidos) de un documento Markdown",
      params={**TXT, "max_level": {"type": "integer"}}, tags=T)
def markdown_toc(ctx, text=None, path=None, max_level=3):
    lines, fence = [], False
    for line in load_text(ctx, text, path).splitlines():
        if line.strip().startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        if m and len(m.group(1)) <= max_level:
            lv, title = len(m.group(1)), m.group(2)
            lines.append(f"{'  ' * (lv - 1)}- [{title}](#{_slug(title)})")
    return "\n".join(lines) or "El documento no tiene encabezados"


@tool("markdown_to_text", "Quita el formato Markdown y deja texto plano (útil antes de resumir o indexar)",
      params=TXT, tags=T)
def markdown_to_text(ctx, text=None, path=None):
    t = load_text(ctx, text, path)
    t = re.sub(r"```.*?\n(.*?)```", r"\1", t, flags=re.S)
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*+]\s+", "• ", t, flags=re.M)
    t = re.sub(r"(\*\*|__|\*|_|~~|`)(.+?)\1", r"\2", t)
    t = re.sub(r"^\s*([-*_]\s*){3,}$", "", t, flags=re.M)
    t = re.sub(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$", "", t, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", t.replace("|", " ")).strip()


def _hash(p, algo):
    h = hashlib.new(algo)
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


@tool("file_hash", "Huella (sha256, md5, sha1…) de un fichero o texto para verificar integridad",
      params={"path": {"type": "string"}, "text": {"type": "string"}, "algorithm": {"type": "string"}}, tags=T)
def file_hash(ctx, path=None, text=None, algorithm="sha256"):
    if path:
        p = ctx.policy.check_path(path, False)
        return {"file": path, "bytes": p.stat().st_size, algorithm: _hash(p, algorithm)}
    if text is None:
        return ToolResult(False, error="indica 'path' o 'text'")
    return {algorithm: hashlib.new(algorithm, text.encode("utf-8")).hexdigest()}


@tool("find_duplicate_files", "Encuentra ficheros duplicados (mismo contenido) en una carpeta del workspace",
      params={"path": {"type": "string"}, "min_bytes": {"type": "integer"}}, tags=T)
def find_duplicate_files(ctx, path=".", min_bytes=1):
    root = ctx.policy.check_path(path, False)
    by_size: dict[int, list] = {}
    for p in root.rglob("*"):
        if p.is_file() and not p.is_symlink() and ".git" not in p.parts:
            s = p.stat().st_size
            if s >= min_bytes:
                by_size.setdefault(s, []).append(p)
    groups: dict[str, list] = {}
    sizes: dict[str, int] = {}
    for s, ps in by_size.items():
        if len(ps) > 1:
            for p in ps:
                h = _hash(p, "sha256")
                groups.setdefault(h, []).append(str(p.relative_to(root)))
                sizes[h] = s
    dups = [{"files": v, "bytes": sizes[h]} for h, v in groups.items() if len(v) > 1]
    return {"groups": dups, "wasted_bytes": sum(d["bytes"] * (len(d["files"]) - 1) for d in dups)} if dups \
        else "No hay duplicados"


@tool("zip_files", "Comprime ficheros o carpetas del workspace en un .zip",
      params={"paths": {"type": "array"}, "out": {"type": "string"}}, required=["paths", "out"], tags=T)
def zip_files(ctx, paths, out):
    dst = ctx.policy.check_path(out, True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for raw in paths:
            src = ctx.policy.check_path(raw, False)
            items = [src] if src.is_file() else [p for p in src.rglob("*") if p.is_file()]
            for p in items:
                if p.resolve() == dst.resolve():
                    continue
                z.write(p, p.relative_to(src.parent))
                n += 1
    return f"{out}: {n} ficheros, {dst.stat().st_size} bytes"


@tool("unzip_file", "Descomprime un .zip del workspace (protegido contra rutas maliciosas) o lista su contenido",
      params={"path": {"type": "string"}, "dest": {"type": "string"}, "list_only": {"type": "boolean"}},
      required=["path"], tags=T)
def unzip_file(ctx, path, dest=None, list_only=False):
    src = ctx.policy.check_path(path, False)
    with zipfile.ZipFile(src) as z:
        if list_only:
            return [{"name": i.filename, "bytes": i.file_size} for i in z.infolist()][:1000]
        root = ctx.policy.check_path(dest or src.with_suffix("").name, True)
        root.mkdir(parents=True, exist_ok=True)
        base = root.resolve()
        for i in z.infolist():
            target = (root / i.filename).resolve()
            if base != target and base not in target.parents:
                return ToolResult(False, error=f"ruta peligrosa en el zip: {i.filename}")
        z.extractall(root)
        return f"{len(z.infolist())} entradas extraídas en {root.relative_to(ctx.workspace) if ctx.workspace in root.parents else root}"


# nombre pip, categoría, para qué sirve, ¿funciona en el móvil sin compilar? (puro Python / ya incluido)
LIBS = [
    ("numpy", "numérico", "arrays y álgebra lineal, base de casi todo", False),
    ("pandas", "datos", "tablas (DataFrame), limpieza y análisis", False),
    ("polars", "datos", "DataFrames muy rápidos (Rust)", False),
    ("pyarrow", "datos", "formato columnar Arrow/Parquet", False),
    ("scipy", "numérico", "estadística, optimización, señales", False),
    ("scikit-learn", "ml", "ML clásico: clasificación, regresión, clustering", False),
    ("xgboost", "ml", "gradient boosting de alto rendimiento", False),
    ("lightgbm", "ml", "gradient boosting rápido y ligero", False),
    ("catboost", "ml", "boosting con variables categóricas", False),
    ("statsmodels", "estadística", "modelos estadísticos y series temporales", False),
    ("optuna", "ml", "optimización de hiperparámetros", True),
    ("torch", "deep learning", "PyTorch: redes neuronales y entrenamiento", False),
    ("tensorflow", "deep learning", "TensorFlow/Keras", False),
    ("keras", "deep learning", "API de alto nivel para redes", False),
    ("jax", "deep learning", "cálculo diferenciable acelerado", False),
    ("lightning", "deep learning", "entrenamiento organizado sobre PyTorch", False),
    ("onnxruntime", "inferencia", "ejecutar modelos ONNX en CPU/GPU/NPU", False),
    ("transformers", "nlp", "modelos de Hugging Face (texto, visión, audio)", False),
    ("datasets", "datos", "conjuntos de datos de Hugging Face", False),
    ("tokenizers", "nlp", "tokenizadores rápidos", False),
    ("sentence-transformers", "embeddings", "embeddings de frases", False),
    ("peft", "llm", "ajuste fino eficiente (LoRA)", False),
    ("accelerate", "llm", "entrenamiento distribuido / multi-dispositivo", True),
    ("bitsandbytes", "llm", "cuantización 8/4 bits", False),
    ("llama-cpp-python", "llm", "bindings de llama.cpp (GGUF local)", False),
    ("vllm", "llm", "servidor de LLM de alto rendimiento (GPU)", False),
    ("openai", "llm", "cliente API compatible OpenAI (sirve con llama-server)", True),
    ("anthropic", "llm", "cliente de la API de Claude", True),
    ("ollama", "llm", "cliente para Ollama", True),
    ("langchain", "agentes", "cadenas, RAG y agentes con LLM", True),
    ("langgraph", "agentes", "agentes como grafos de estado", True),
    ("llama-index", "rag", "indexado y RAG sobre documentos", True),
    ("haystack-ai", "rag", "pipelines de búsqueda y QA", True),
    ("dspy", "llm", "programar prompts y optimizarlos", True),
    ("instructor", "llm", "salidas estructuradas con Pydantic", True),
    ("outlines", "llm", "generación guiada por gramática/JSON", False),
    ("guidance", "llm", "plantillas de control de generación", False),
    ("pydantic", "utilidades", "validación de datos y esquemas", False),
    ("tiktoken", "nlp", "contar tokens (BPE de OpenAI)", False),
    ("faiss-cpu", "vectores", "búsqueda vectorial rápida", False),
    ("chromadb", "vectores", "base de datos vectorial embebida", False),
    ("qdrant-client", "vectores", "cliente de Qdrant", True),
    ("hnswlib", "vectores", "índice ANN HNSW", False),
    ("rank-bm25", "rag", "búsqueda BM25", True),
    ("spacy", "nlp", "NLP industrial: entidades, sintaxis", False),
    ("nltk", "nlp", "NLP clásico y corpus", True),
    ("gensim", "nlp", "word2vec y modelos de temas", False),
    ("textblob", "nlp", "NLP sencillo (sentimiento, etiquetas)", True),
    ("rapidfuzz", "nlp", "coincidencia difusa de cadenas", False),
    ("langdetect", "nlp", "detección de idioma", True),
    ("opencv-python", "visión", "visión por computador", False),
    ("pillow", "visión", "abrir y transformar imágenes", False),
    ("scikit-image", "visión", "procesado de imágenes", False),
    ("ultralytics", "visión", "YOLO: detección y segmentación", False),
    ("timm", "visión", "modelos de visión preentrenados", False),
    ("open-clip-torch", "visión", "CLIP: imagen-texto", False),
    ("diffusers", "generativo", "difusión (Stable Diffusion…)", False),
    ("easyocr", "visión", "OCR multilingüe", False),
    ("pytesseract", "visión", "OCR con Tesseract", True),
    ("openai-whisper", "audio", "reconocimiento de voz", False),
    ("faster-whisper", "audio", "Whisper optimizado (CTranslate2)", False),
    ("librosa", "audio", "análisis de audio y música", False),
    ("soundfile", "audio", "leer/escribir audio", False),
    ("TTS", "audio", "síntesis de voz (Coqui)", False),
    ("matplotlib", "visualización", "gráficas", False),
    ("seaborn", "visualización", "gráficas estadísticas", False),
    ("plotly", "visualización", "gráficas interactivas", True),
    ("networkx", "grafos", "análisis de grafos", True),
    ("torch-geometric", "grafos", "redes neuronales de grafos", False),
    ("shap", "explicabilidad", "explicar predicciones", False),
    ("mlflow", "mlops", "seguimiento de experimentos", False),
    ("wandb", "mlops", "seguimiento de experimentos en la nube", True),
    ("gradio", "interfaces", "interfaces web para modelos", False),
    ("streamlit", "interfaces", "apps de datos rápidas", False),
    ("fastapi", "servicio", "APIs web para servir modelos", False),
    ("requests", "utilidades", "HTTP (incluido en CodeForge)", True),
    ("beautifulsoup4", "datos", "extraer datos de HTML (incluido)", True),
    ("pyyaml", "utilidades", "YAML (incluido)", True),
    ("pypdf", "documentos", "leer y dividir PDF", True),
    ("python-docx", "documentos", "leer/escribir Word", False),
    ("openpyxl", "documentos", "leer/escribir Excel", True),
    ("unstructured", "documentos", "extraer texto de cualquier documento", False),
    ("trafilatura", "datos", "extraer el texto principal de webs", False),
    ("sympy", "numérico", "álgebra simbólica", True),
    ("gymnasium", "refuerzo", "entornos de aprendizaje por refuerzo", False),
    ("stable-baselines3", "refuerzo", "algoritmos de RL", False),
    ("prophet", "series", "predicción de series temporales", False),
    ("sktime", "series", "ML para series temporales", False),
    ("imbalanced-learn", "ml", "datos desbalanceados", False),
    ("evaluate", "mlops", "métricas de evaluación de Hugging Face", True),
]


@tool("ai_library_guide", "Guía de las librerías de IA más útiles de Python: para qué sirven, cómo instalarlas y si funcionan en el móvil",
      params={"query": {"type": "string", "description": "tema o nombre (p. ej. 'rag', 'visión', 'torch')"},
              "category": {"type": "string"}}, tags=T)
def ai_library_guide(ctx, query=None, category=None):
    q = (query or "").lower()
    res = [{"pip": n, "category": c, "use": u, "mobile": "sí (puro Python)" if m else "necesita binarios (PC o Termux)",
            "install": f"pip install {n}"}
           for n, c, u, m in LIBS
           if (not category or category.lower() in c) and (not q or q in n.lower() or q in c or q in u.lower())]
    return {"total": len(res), "note": "Las 100 herramientas 'ia' de CodeForge ya cubren lo básico sin instalar nada; "
                                       "usa install_package para añadir una librería pura en Python.",
            "libraries": res} if res else f"Nada sobre '{query or category}'. Categorías: " + \
        ", ".join(sorted({c for _, c, _, _ in LIBS}))
