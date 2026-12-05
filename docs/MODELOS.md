# Gestor de modelos

CodeForge reúne en un solo sitio todos los modelos que usas: los de lenguaje y también los de imagen.
Está en **Configuración → Modelos** (WebUI), en el comando `codeforge modelos` y en el chat (`/modelos`).
El agente también puede usarlo con las herramientas `installed_models`, `activate_model` y `generate_image`.

## Tipos que reconoce

El tipo se detecta leyendo solo la cabecera de cada fichero (GGUF y safetensors), sin cargar el modelo.
Los `.ckpt`, `.pt`, `.pth` y `.bin` no se abren nunca, porque pueden ejecutar código al cargarse; su tipo
se deduce por la carpeta o el nombre, y se marcan con un aviso.

| Tipo | Ejemplos | Papel al activarlo |
|---|---|---|
| Lenguaje | Qwen, Llama, Gemma, Mistral en GGUF | `llm.model_path`. Si en la misma carpeta hay un `mmproj` de la misma familia, se empareja solo. Si el contexto configurado supera el del modelo, se ajusta |
| Visión | `mmproj-*.gguf` | `llm.mmproj_path` |
| Embeddings | nomic-embed, bge, Qwen3-Embedding en GGUF | `llm.embed_model_path` (se sirve en un segundo llama-server; tras cambiarlo, *Recalcular embeddings* del grafo) |
| LoRA | Kohya, LyCORIS, PEFT en safetensors; adaptadores GGUF de llama.cpp | Imagen: `image.loras` con su peso. Lenguaje (GGUF): `llm.lora_paths` |
| Imagen | SD 1.5, SD 2, SDXL, SD3, Flux (`.safetensors` o `.gguf`) | `image.model`. Indica la familia y si el fichero trae VAE y codificadores o solo la red de difusión |
| ControlNet | canny, depth, openpose… | `image.controlnet`. Se usa cuando das una imagen guía |
| VAE | `sdxl_vae`, `ae.safetensors` | `image.vae` |
| Codificador de texto | `clip_l`, `clip_g`, `t5xxl` | `image.clip_l`, `image.clip_g`, `image.t5xxl` o `image.text_llm` |
| Textual inversion | `easynegative` | `image.embd_dir` (su carpeta) |
| Escalado | `4x-UltraSharp`, RealESRGAN | `image.upscaler` |
| Voz | Whisper | (solo catálogo) |

Si la detección se equivoca, cambia el tipo en el desplegable de la tabla; se guarda en
`data/models.json` y se respeta en adelante. Ahí también se guardan el alias y las notas de cada modelo,
por ejemplo las palabras clave de una LoRA.

## Carpetas

- `models/` es la carpeta propia. Las descargas e importaciones van a `models/<tipo>/`.
- **Carpetas vigiladas**: añade las de otras aplicaciones, como `D:\ComfyUI\models` o
  `~/stable-diffusion-webui/models`, y CodeForge usará esos modelos sin copiarlos. Se reconocen sus
  subcarpetas habituales (`checkpoints`, `loras`, `controlnet`, `vae`, `upscale_models`, `embeddings`,
  `clip`…). Los ficheros de carpetas externas nunca se borran desde CodeForge.

## Activar y aplicar

- Los modelos de **lenguaje, visión, embeddings y LoRA de lenguaje** se aplican al reiniciar
  llama-server: botón *Aplicar y reiniciar* o `codeforge modelos aplicar`.
- Los de **imagen** se usan en la siguiente imagen, sin reiniciar nada.
- Puedes tener varias LoRA de imagen activas, cada una con su peso, y quitarlas con ✕.
- En Android, el modelo de lenguaje que actives se mantiene al reabrir la app.

## Descargar

- **Hugging Face**: escribe una búsqueda o pega `usuario/repo`, elige el fichero y *Descargar*. Se
  reanuda si se corta y se verifica con SHA-256. Respeta `HF_ENDPOINT` si usas un espejo.
- **URL directa** (Civitai u otra web): pégala y elige el tipo si no se deduce del nombre.
- El progreso aparece en la tarjeta. Al terminar, el modelo aparece en la tabla.

## Generar imágenes

Para generar imágenes, CodeForge usa [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp),
que funciona en CPU, CUDA, Vulkan y Metal. **No viene incluido en el instalador.** Descarga `sd-cli` de
sus *releases* para tu sistema y ponlo en `bin/` dentro de la carpeta de CodeForge, o indica su ruta en
`image.sd_bin`. La tarjeta avisa si falta.

Con un modelo de imagen activo:

- WebUI: *Probar la imagen* con un prompt. La imagen se guarda en `workspace/imagenes/`.
- CLI: `codeforge modelos imagen "un faro al atardecer, acuarela" --out faro.png`
- Agente o chat: «genera una imagen de…» usa la herramienta `generate_image`, que admite `init_image`
  (img2img) y `control_image` (ControlNet).

Se aplican solos el VAE, las LoRA con su peso, los codificadores de texto, la textual inversion y el
escalado activos. Si el modelo es Flux o SD3 y solo trae la red de difusión, se carga con
`--diffusion-model`; activa también su VAE (`ae`), `clip_l` y `t5xxl` (SD3: `clip_l` y `clip_g`). Si
faltan, CodeForge no genera y dice cuáles: sin codificadores de texto el prompt se ignoraría. Tamaño, pasos
y CFG por defecto dependen de la familia y se pueden fijar en la sección `image` de `config.yaml`.

Para que la imagen se parezca a lo que pides:

- **Prompt en inglés.** Los codificadores CLIP de SD 1.5, SD 2 y SDXL solo entienden inglés. Si escribes en
  español, el modelo de lenguaje local lo traduce antes de generar (si llama-server está en marcha) y la
  WebUI muestra el prompt traducido.
- **Resolución de entrenamiento.** Muy por encima de ella (512 en SD 1.5, 768 en SD 2, 1024 en SDXL, SD3 y
  Flux) el modelo repite el motivo y salen imágenes como fractales. CodeForge genera a su resolución y, si
  tu `sd-cli` lo admite, amplía al tamaño pedido con un segundo pase (*highres fix*).
- Cada generación deja el comando y la salida de `sd-cli` en `data/sd-cli.log`.

## Línea de comandos

```
codeforge modelos                       # lista por tipos, con ★ los activos
codeforge modelos lista lora            # solo un tipo
codeforge modelos activos
codeforge modelos activar models/lora/pixel.safetensors lora 0.8
codeforge modelos activar Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf
codeforge modelos aplicar               # reinicia llama-server con lo activo
codeforge modelos desactivar lora models/lora/pixel.safetensors
codeforge modelos tipo raro.safetensors controlnet
codeforge modelos buscar flux gguf
codeforge modelos descargar city96/FLUX.1-schnell-gguf flux1-schnell-Q4_0.gguf image
codeforge modelos descargar https://civitai.com/api/download/models/12345 lora
codeforge modelos importar ~/Descargas/modelo.safetensors
codeforge modelos carpeta D:/ComfyUI/models
codeforge modelos borrar models/vae/viejo.safetensors
codeforge modelos imagen "un gato astronauta" --out gato.png
```
