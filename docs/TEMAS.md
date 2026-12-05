# Temas visuales y avatar de la WebUI

## Elegir tema

En la cabecera de la WebUI: el selector de tema y el botón de modo (◐ automático, ☀ claro, ☾ oscuro).
En **Configuración → Apariencia** tienes una vista previa de cada tema. La elección se guarda en
`config.yaml` (`webui.theme`, `webui.theme_mode`) y se aplica en todos tus navegadores.

| Tema | Modo | Carácter |
|---|---|---|
| **Forja** (por defecto) | claro y oscuro | Cálido, acento cobre |
| **Grafito** | claro y oscuro | Neutro, acento azul |
| **Fiordo** | claro y oscuro | Azules fríos y suaves |
| **Papel** | siempre claro | Papel envejecido, tipografía con serifa |
| **Terminal** | siempre oscuro | Fósforo verde, todo monoespaciado |
| **Holograma** | siempre oscuro | Interfaz de ciencia ficción: cian holográfico, ámbar, rejilla, brillo y líneas de escaneo |
| **Alto contraste** | claro y oscuro | Máxima legibilidad |

Todos cumplen un contraste mínimo de 4,5:1 (WCAG AA) en texto, texto secundario y botones.

## Crear un tema

Crea un fichero JSON en `data/themes/` (carpeta configurable con `webui.themes_dir`). Aparece en el
selector al recargar la página. Si se llama igual que uno incluido, lo sustituye.

```json
{
  "name": "mio",
  "label": "Mi tema",
  "description": "Rosa sobre blanco",
  "radius": 14,
  "radius_sm": 8,
  "fonts": {"sans": "Inter, system-ui, sans-serif", "mono": "JetBrains Mono, monospace"},
  "effects": ["glow"],
  "light": {
    "bg": "#fdf6f8", "panel": "#ffffff", "panel2": "#f6e9ee", "ink": "#2a1720", "mute": "#6e5560",
    "line": "#ecd6df", "acc": "#c0306b", "acc-ink": "#ffffff", "ok": "#2f7d4f", "bad": "#b3362c",
    "warn": "#8a5a00", "info": "#2b5f9e", "purple": "#7a5cc4"
  },
  "dark": { "…": "los mismos 13 colores para el modo oscuro (opcional)" }
}
```

| Campo | Significado |
|---|---|
| `light` / `dark` | Colores de cada modo. Con solo uno, el tema es fijo en ese modo. Hacen falta los 13 |
| `bg`, `panel`, `panel2` | Fondo de la página, tarjetas, elementos secundarios |
| `ink`, `mute`, `line` | Texto, texto secundario, bordes |
| `acc`, `acc-ink` | Color de acento y texto sobre él (botones) |
| `ok`, `bad`, `warn`, `info`, `purple` | Éxito, error, aviso, información, aprendizaje |
| `fonts.sans`, `fonts.mono` | Familias tipográficas (solo fuentes instaladas: CodeForge no descarga nada) |
| `radius`, `radius_sm` | Redondeo de tarjetas y de controles (0–24 px) |
| `effects` | Efectos opcionales (abajo) |

Los valores se validan: solo se aceptan colores (`#hex`, `rgb()`, `hsl()`, `oklch()` o nombres) y listas de
fuentes. Si un tema tiene un error, la pestaña **Apariencia** lo indica y el tema no se carga.

### Efectos

| Efecto | Qué hace |
|---|---|
| `grid` | Rejilla tenue y halo en el fondo; paneles semitransparentes |
| `glow` | Brillo en bordes, botones, títulos e indicadores |
| `corners` | Esquinas de marco en las tarjetas |
| `caps` | Títulos y navegación en mayúsculas espaciadas |
| `scanlines` | Líneas de escaneo sobre la página (se desactivan al imprimir y con «reducir transparencia») |

## Avatar

Junto al cuadro de tarea hay un avatar animado con forma de **grafo de conocimiento**: una esfera de nodos
conectados que gira y lanza pulsos por las conexiones mientras el agente trabaja. Toma los colores del tema y:

- cambia de estado: en espera, pensando, trabajando (muestra la herramienta), verificando, **esperando tu
  permiso** (color de aviso), terminado (éxito) o con fallos (error);
- **crece con lo aprendido**: cada lección y cada procedimiento guardados en memoria añaden nodos;
- respeta «reducir movimiento» del sistema (se dibuja estático).

Para usar una imagen propia (PNG, JPG, WebP, GIF o SVG, máx. 5 MB):

```yaml
webui:
  avatar: data/mi-avatar.png
```
