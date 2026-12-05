# Herramientas

El agente actúa a través de herramientas. Hay **145 integradas** (42 básicas, 3 del [gestor de modelos](MODELOS.md) y una **biblioteca de 100 de IA**) (lista completa con parámetros en
[HERRAMIENTAS_REFERENCIA.md](HERRAMIENTAS_REFERENCIA.md), generada a partir del código) y puede **crear las
suyas** cuando le falta una capacidad.

| Grupo | Herramientas |
|---|---|
| Ficheros | `read_file` (por ventanas de 400 líneas), `write_file`, `edit_file` (tolera sangría distinta; no aplica cambios que rompen la sintaxis), `edit_lines`, `list_dir`, `search_code`, `delete_path`, `undo_file` |
| Ejecución | `run_shell` (contenedor o anfitrión), `run_python`, `run_tests`, `lint_code`, `install_package`, `git` |
| Web | `web_search`, `fetch_url`, `download_file`, `browser` (Chromium con capturas para visión) |
| Sistema anfitrión | `screenshot`, `mouse`, `keyboard`, `open_app`, `processes`, `clipboard`, `system_info` |
| Visión | `analyze_image`, `locate_on_screen`, `click_element` |
| Conocimiento | `repo_map` (mapa del proyecto: ficheros y funciones), `code_graph`, `remember`, `recall`, `ask_user`, `graph_link`, `graph_search`, `find_tools` |
| Toolsmith | `create_tool`, `update_tool`, `rollback_tool`, `delete_tool`, `view_tool`, `list_plugins` |

## Biblioteca de IA (100 herramientas)

Lo más útil del ecosistema de IA de Python (NLTK, scikit-learn, pandas, SciPy, sentence-transformers,
LangChain…), reimplementado en Python puro para que funcione en cualquier equipo, también en el móvil, sin
instalar nada. Todas llevan la etiqueta `ia` más su categoría:

| Categoría | Nº | Ejemplos |
|---|---|---|
| `texto` | 20 | `extract_keywords`, `summarize_extractive`, `sentiment`, `detect_language`, `extract_entities`, `fuzzy_match`, `chunk_text` |
| `rag` | 10 | `build_index` + `query_index` (BM25 + embeddings), `rag_answer` con citas, `cluster_texts`, `rerank` |
| `llm` | 12 | `llm_summarize`/`llm_translate`/`llm_answer_from_text` de **cualquier tamaño** (troceo + combinación), `llm_classify`, `llm_extract`, `llm_extract_triples` |
| `datos` | 16 | `data_describe`, `data_filter`, `data_groupby`, `data_pivot`, `data_join`, `json_query`, `detect_outliers`, `train_test_split` |
| `matemáticas` | 12 | `calculate`, `stats_summary`, `linear_regression`, `t_test`, `chi_square`, `matrix_ops`, `numeric_calculus` |
| `ml` | 14 | `kmeans_cluster`, `knn_classify`, `naive_bayes_train`, `logistic_regression_train`, `decision_tree_train`, `mlp_train`, `model_predict`, `pca`, `cross_validate` |
| `código` | 8 | `python_ast_summary`, `code_complexity`, `find_todos`, `diff_text`, `regex_test`, `docstring_stub` |
| `documentos` | 8 | `html_to_text`, `markdown_toc`, `zip_files`, `find_duplicate_files`, `ai_library_guide` (las ~90 librerías de IA más usadas: para qué sirven, `pip install` y si funcionan en el móvil) |

Los modelos entrenados se guardan en `<workspace>/.codeforge/models/` y los índices en `.codeforge/indexes/`.

**Selección automática.** 145 herramientas no caben en el contexto de un modelo pequeño. En cada paso se
envían las básicas y las `tools.ia_top_k` de IA más relevantes para el objetivo (por palabras y embeddings);
la gramática JSON se restringe a esas mismas. Si el modelo necesita otra, la busca con `find_tools` y en el
paso siguiente ya la tiene. En el chat también se limitan las básicas para que el catálogo no pase de un
tercio del contexto.

## Ámbitos

| Ámbito | Dónde actúa | Permiso |
|---|---|---|
| `workspace` | Ficheros del workspace | Siempre (fuera del workspace pasa por la política) |
| `sandbox` | Dentro de PyBox | Siempre |
| `host` | Tu sistema: ratón, teclado, apps, procesos, comandos con `target=host` | Según `safety.mode` (ver [Seguridad](SEGURIDAD.md)) |

## Cómo elige el modelo una herramienta

Cada paso, el modelo recibe el catálogo (con la tasa de éxito de cada herramienta) y responde
`{thought, action, args}`. El esquema JSON que se envía a llama.cpp tiene **una alternativa por
herramienta** con sus argumentos obligatorios y sus tipos; llama.cpp lo convierte en gramática, así que el
modelo **no puede** inventarse una herramienta ni olvidar un argumento obligatorio.

## Herramientas creadas por el agente

Cuando necesita algo que no existe y lo va a usar más de una vez, el agente escribe un plugin y sus tests:

```python
from codeforge.tools.base import tool, ToolResult

@tool("csv_resumen", "Resume un CSV del workspace: filas, columnas y tipos",
      params={"path": {"type": "string", "description": "ruta relativa"}}, required=["path"])
def csv_resumen(ctx, path):
    import csv
    p = ctx.policy.check_path(path, write=False)
    filas = list(csv.reader(p.open(encoding="utf-8")))
    return {"filas": len(filas) - 1, "columnas": filas[0] if filas else []}
```

Tests (los ejecuta el validador; `tools["nombre"](**args)` llama a la herramienta):

```python
(ctx.workspace / "d.csv").write_text("a,b\n1,2\n")
assert tools["csv_resumen"](path="d.csv") == {"filas": 1, "columnas": ["a", "b"]}
```

### Ciclo de vida

1. **Análisis estático**: sintaxis, decorador `@tool`, primer parámetro `ctx`, avisos de llamadas sensibles
   (`eval`, `rmtree`, `kill`…) y de módulos de sistema sin `scope="host"`.
2. **Validación aislada**: los tests se ejecutan dentro de un **PyBox desechable**, sin red y sin ver tu disco.
3. **Publicación**: la versión anterior se archiva en `data/tools/_versions/<plugin>/vN.py` y la nueva va a
   `data/tools/<plugin>.py`.
4. **Recarga en caliente**: disponible en el siguiente paso y en futuras sesiones.
5. **Mejora y vuelta atrás**: `update_tool` (con los mismos tests si no se dan otros), `rollback_tool`,
   `delete_tool` (si sustituía a una integrada con `override=true`, la integrada vuelve).

Desde la WebUI (pestaña **Herramientas**) puedes ver el código de cualquier herramienta, el historial de
versiones de los plugins y revertirlos o desactivarlos.

### Escribir plugins a mano

Deja un `.py` en `data/tools/` con funciones decoradas con `@tool`. Se cargan solos (y se recargan al
guardar). El objeto `ctx` ofrece `workspace`, `sandbox`, `policy`, `llm`, `memory`, `registry`, `cfg` y
`extras` (caché por sesión).
