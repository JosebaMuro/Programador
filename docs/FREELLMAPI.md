# FreeLLMAPI: el modelo predeterminado

Desde la 1.9.0, CodeForge usa por defecto **[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi)** (MIT):
un router que corre **en tu equipo** y junta los niveles gratuitos de decenas de proveedores (Google Gemini,
Groq, Cerebras, Mistral, OpenRouter, NVIDIA, Cohere…) detrás de una sola API compatible con OpenAI. Elige el
mejor modelo disponible en cada petición, salta al siguiente cuando uno llega a su límite y te da **una sola
clave** (`freellmapi-…`).

Ventaja: modelos mucho más grandes que los que caben en un PC o un móvil, gratis. **llama.cpp local sigue
ahí** como respaldo automático.

## Qué pasa en cada caso

| Situación | Qué usa CodeForge |
|---|---|
| FreeLLMAPI responde y la clave es válida | FreeLLMAPI (`llm.freellmapi.model`, por defecto `auto`) |
| FreeLLMAPI no está instalado o no está en marcha | llama.cpp local (`llm.model_path`), sin cortar nada |
| Falta la clave o es incorrecta | llama.cpp local; `codeforge doctor` y la WebUI te lo dicen |
| Todos los proveedores agotados / sin internet a mitad de una tarea | pasa a llama.cpp local y vuelve a probar FreeLLMAPI cada 5 minutos |
| `offline: true` | **nunca** FreeLLMAPI: solo llama.cpp local |
| `llm.backend: server` | solo llama.cpp local (como hasta la 1.8.0) |

Los **embeddings** de la memoria y del grafo siguen siendo locales: lo que CodeForge recuerda no sale del equipo
y la memoria no cambia según el proveedor que toque.

## Privacidad

El router es local, pero **el texto de cada petición** (tu tarea, el código que lee el agente, las capturas si
usas visión) **viaja al proveedor** que lo atienda, con las condiciones de su nivel gratuito (algunos usan los
datos para entrenar). Para código privado usa `codeforge freellmapi local` o `offline: true`. FreeLLMAPI es un
proyecto para uso personal y experimentación; respeta las condiciones de cada proveedor.

## Ponerlo en marcha (una vez)

1. **Instalar FreeLLMAPI**: `codeforge freellmapi instalar`
   - Windows: lo instala desde Microsoft Store con `winget` (app de bandeja; panel en `http://127.0.0.1:31415`).
   - Linux/macOS: script oficial con Docker (`~/freellmapi`, panel en `http://localhost:3001`). En macOS
     también hay app `.dmg` en sus Releases.
   - Android: CodeForge en el móvil usa llama.cpp local; si quieres FreeLLMAPI ahí, apunta a tu PC
     (`llm.freellmapi.url: http://IP-DEL-PC:3001` + `llm.allow_remote: true`, y en FreeLLMAPI
     `HOST_BIND=0.0.0.0`, solo en tu red de casa).
2. **Añadir las claves gratuitas** de los proveedores que quieras en el panel (página **Keys**):
   `codeforge freellmapi panel`. Cuantas más, más capacidad.
3. **Dar a CodeForge la clave unificada** (cabecera de la página Keys):
   `codeforge freellmapi clave freellmapi-…` (o en la WebUI: Configuración → «FreeLLMAPI: clave unificada»,
   o la variable de entorno `FREELLMAPI_API_KEY`).
4. Comprobar: `codeforge freellmapi probar` (dice qué proveedor respondió).

## Comandos

| Comando | Qué hace |
|---|---|
| `codeforge freellmapi` | Estado: si responde, si la clave vale y cuántos modelos hay listos |
| `codeforge freellmapi clave <freellmapi-…>` | Guarda la clave unificada en `config.yaml` |
| `codeforge freellmapi url <url>` | Fija la dirección (vacío = buscar en `127.0.0.1:3001` y `:31415`) |
| `codeforge freellmapi modelo <m>` | `auto`, `auto:fast`, `auto:smart`, `auto:<perfil>` (cadenas del panel) o un id de modelo |
| `codeforge freellmapi instalar` | Instala FreeLLMAPI por su vía oficial |
| `codeforge freellmapi panel` | Abre el panel de FreeLLMAPI |
| `codeforge freellmapi probar` | Pregunta de prueba |
| `codeforge freellmapi local` / `usar` | Solo llama.cpp local / volver a FreeLLMAPI como predeterminado |

## Configuración

```yaml
llm:
  backend: freellmapi
  freellmapi:
    url: ""            # vacío = autodetectar
    api_key: ""        # o FREELLMAPI_API_KEY
    model: auto
    vision: true       # enviar imágenes (hace falta un modelo con visión en tu cadena)
    fallback: true     # false = si FreeLLMAPI falla, error en lugar de llama.cpp local
    timeout: 300
  local_backend: server  # respaldo: server (llama-server) | inproc (llama-cpp-python)
```

Una URL que no sea de este equipo exige `llm.allow_remote: true`, igual que con llama-server.

## Problemas

| Mensaje | Solución |
|---|---|
| «FreeLLMAPI no responde en http://127.0.0.1:3001/v1» | Arranca la app de escritorio o `docker compose up -d` en `~/freellmapi` |
| «falta la clave unificada o no es válida» | `codeforge freellmapi clave freellmapi-…` |
| Respuestas raras o JSON inválido | Prueba `codeforge freellmapi modelo auto:smart` o crea en el panel un perfil de modelos de código y usa `auto:<perfil>` |
| Error 422 `no_vision_model` | Añade un modelo con visión a tu cadena, o `llm.freellmapi.vision: false` |
