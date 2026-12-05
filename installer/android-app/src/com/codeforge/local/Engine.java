package com.codeforge.local;

import android.app.ActivityManager;
import android.app.Notification;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.res.AssetManager;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.opengl.EGL14;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLSurface;
import android.opengl.GLES20;
import android.os.Build;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.FileReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * Motor de CodeForge en el móvil, sin Termux ni nube:
 *  1. extrae Python (stdlib .pyc), las dependencias y CodeForge en la carpeta privada de la app;
 *  2. detecta el SoC (Snapdragon serie 8, Google Tensor…), la memoria, los núcleos rápidos, la GPU y la NPU,
 *     y ajusta hilos, contexto y caché del modelo a ese hardware (data/hardware.json lo muestra la WebUI);
 *  3. descarga (una vez) el modelo GGUF de Hugging Face, reanudable y verificado con SHA-256;
 *  4. arranca llama-server (variante i8mm o dotprod según la CPU) y la WebUI de CodeForge.
 * Todo corre en 127.0.0.1; tras la descarga del modelo no necesita conexión.
 */
public class Engine extends Service {
    static final String VERSION = "1.9.0";
    static final int LLAMA_PORT = 8080, UI_PORT = 7860;
    static final String HF = "https://huggingface.co";

    // estado que lee la actividad
    static volatile String status = "Preparando…";
    static volatile int progress = -1;          // 0-100 durante la descarga, -1 indeterminado
    static volatile boolean ready, failed, running;
    static volatile String hwSummary = "";

    Process llama, python;

    @Override public IBinder onBind(Intent i) { return null; }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForeground(1, notification("CodeForge en marcha (100 % local)"));
        if (!running) {
            running = true;
            failed = false;
            new Thread(new Runnable() { public void run() { boot(); } }, "codeforge-boot").start();
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        stopAll();
        running = false;
        ready = false;
        super.onDestroy();
    }

    void stopAll() {
        if (python != null) python.destroy();
        if (llama != null) llama.destroy();
    }

    Notification notification(String text) {
        Notification.Builder b = new Notification.Builder(this);
        try {   // API 26+ por reflexión (se compila contra android.jar 23)
            Class<?> ch = Class.forName("android.app.NotificationChannel");
            Object c = ch.getConstructor(String.class, CharSequence.class, int.class).newInstance("cf", "CodeForge", 2);
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            nm.getClass().getMethod("createNotificationChannel", ch).invoke(nm, c);
            b.getClass().getMethod("setChannelId", String.class).invoke(b, "cf");
        } catch (Exception ignored) { }
        return b.setContentTitle("CodeForge").setContentText(text).setSmallIcon(getApplicationInfo().icon).setOngoing(true).build();
    }

    static void say(String s) { status = s; }

    // ------------------------------------------------------------------ arranque
    void boot() {
        try {
            File home = getFilesDir();
            install(home);
            Hw hw = detect(this);
            hw.accel = yamlValue(new File(home, "app/config.yaml"), "android", "accel", "auto");
            hwSummary = hw.summary() + "\nAcelerador: " + hw.accelerator();
            File app = new File(home, "app");
            Model m = ensureModel(new File(app, "models"), hw);
            autotune(app, hw, m);
            hwSummary = hw.summary() + "\nAcelerador: " + hw.accelerator();
            writeConfig(app, hw, m);
            writeHardware(app, hw, m);
            writeResolv(app);
            startLlama(app, hw, m);
            startPython(home, app);
            say("Listo");
            ready = true;
        } catch (Throwable e) {
            failed = true;
            say("Error: " + e.getMessage());
            log("boot", e);
        }
    }

    // 1 · extracción (solo la primera vez o al actualizar la app)
    void install(File home) throws IOException {
        File marker = new File(home, "installed-" + VERSION);
        if (marker.exists()) return;
        say("Instalando CodeForge en el móvil…");
        AssetManager am = getAssets();
        File py = new File(home, "py");
        new File(py, "lib/python3.12/lib-dynload").mkdirs();
        copy(am.open("python312.zip"), new File(py, "lib/python312.zip"));
        unzip(am.open("site-packages.zip"), new File(py, "site-packages"));
        // CodeForge: el código se reemplaza; config, datos, modelos y workspace del usuario se conservan
        File app = new File(home, "app");
        deleteTree(new File(app, "codeforge"));
        unzip(am.open("codeforge.zip"), app);
        for (String n : home.list()) if (n.startsWith("installed-")) new File(home, n).delete();
        marker.createNewFile();
    }

    // 2 · hardware
    static class Hw {
        String soc = "?", family = "ARM64", gpu = "", npu = "";
        boolean i8mm, dotprod, vulkan, opencl;
        int cores, bigCores;
        long ramMb;
        Tuner.Topo topo;
        Tuner.Soc profile;                       // perfil conocido (Snapdragon 865 … 8 Elite Gen 5) o null
        Tuner.Result tuned;                      // resultado del autoajuste (null = valores por defecto)

        String variant() { return i8mm ? "i8mm" : "dotprod"; }

        /** Hilos de generación: el autoajuste manda; si no, todos los núcleos rápidos (sin los A5xx). */
        int threads() { return tuned != null ? tuned.t : Math.max(2, Math.min(bigCores, 8)); }

        /** Hilos para leer el prompt (cálculo puro). */
        int batchThreads() { return tuned != null ? tuned.tb : threads(); }

        /** Contexto según la RAM; la caché KV va en q8_0 (la mitad que f16). */
        int ctx() { return ramMb >= 15000 ? 32768 : ramMb >= 11000 ? 16384 : 8192; }

        /** Argumentos de llama-server que dependen del hardware (también los usa CodeForge al reiniciarlo). */
        String[] extraArgs() {
            List<String> a = new ArrayList<>(java.util.Arrays.asList("-tb", "" + batchThreads(), "-np", "1", "-fa", "on",
                    "-ctk", "q8_0", "-ctv", "q8_0", "--cache-reuse", "256"));
            // afinidad: los hilos solo en los núcleos rápidos (los A510/A520 frenan a todos los demás en cada paso)
            if (topo != null && topo.fastCount() < topo.cores) {
                a.add("-C"); a.add(topo.mask(true));
                a.add("-Cb"); a.add(topo.mask(tuned == null || !tuned.batchAll));
            }
            return a.toArray(new String[0]);
        }

        String accel = "auto";   // preferencia del usuario (android.accel en config.yaml)

        String accelerator() {
            return "CPU " + (i8mm ? "i8mm" : "dotprod") + " · " + threads() + " hilos generando, " + batchThreads()
                    + " leyendo" + (topo != null && topo.fastCount() < topo.cores ? " · fijados a los núcleos " + topo.list() : "")
                    + (tuned != null ? String.format(Locale.ROOT, " · medido: %.1f t/s", tuned.tg) : "");
        }

        /** Por qué se usa la CPU aunque se haya pedido otra cosa. */
        String accelNote() {
            if ("gpu".equals(accel) || "npu".equals(accel))
                return "Has elegido " + accel.toUpperCase(Locale.ROOT) + ", pero esta versión de la app solo trae llama-server para CPU: se usa la CPU.";
            return "Esta versión de la app solo trae llama-server para CPU.";
        }

        String notes() {
            StringBuilder s = new StringBuilder();
            if (!gpu.isEmpty()) s.append("La GPU (").append(gpu).append(gpu.toLowerCase(Locale.ROOT).contains("adreno")
                    ? ", OpenCL" + (opencl ? "" : " no encontrado") : vulkan ? ", Vulkan" : "")
                    .append(") no se usa: esta versión de llama-server solo incluye CPU. ");
            if (!npu.isEmpty()) s.append("La NPU (").append(npu).append(") no la puede usar llama.cpp. ");
            if (profile != null && !profile.armv9)
                s.append(profile.name).append(" no tiene i8mm: usa modelos de 3B o menos para ir fluido. ");
            return s.append("En CPU, los modelos Q4_0 son los más rápidos.").toString();
        }

        String summary() {
            return family + " · " + (profile != null ? profile.name + " (" + soc + ", " + profile.cores + ")" : soc) + " · " + cores + " núcleos (" + threads() + " rápidos para IA) · "
                    + (ramMb / 1024) + " GB · CPU " + (i8mm ? "ARMv8.6 i8mm" : "ARMv8.2 dotprod")
                    + (gpu.isEmpty() ? "" : " · GPU " + gpu) + (npu.isEmpty() ? "" : " · NPU " + npu);
        }
    }

    // núcleos de eficiencia de ARM (Cortex-A53, A35, A55, A510, A520): restan velocidad si llama.cpp los usa
    static final String[] LITTLE_PARTS = {"0xd03", "0xd04", "0xd05", "0xd46", "0xd80"};

    static Hw detect(Context ctx) {
        Hw h = new Hw();
        String feats = "", impl = "";
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/cpuinfo"))) {
            for (String l; (l = r.readLine()) != null; ) {
                String v = l.indexOf(':') < 0 ? "" : l.substring(l.indexOf(':') + 1).trim();
                if (l.startsWith("Features")) feats = " " + v + " ";
                else if (l.startsWith("Hardware")) h.soc = v;
                else if (l.startsWith("CPU implementer")) impl = v;
            }
        } catch (IOException ignored) { }
        h.i8mm = feats.contains(" i8mm ");
        h.dotprod = feats.contains(" asimddp ");
        String socModel = buildField("SOC_MODEL");
        if (!socModel.isEmpty() && !"unknown".equalsIgnoreCase(socModel)) h.soc = buildField("SOC_MANUFACTURER") + " " + socModel;
        else if ("?".equals(h.soc)) h.soc = Build.HARDWARE;
        String s = (h.soc + " " + Build.HARDWARE + " " + Build.BOARD).toLowerCase(Locale.ROOT);
        if (s.matches(".*(sm8[2-9]\\d\\d|sun|canoe|kalama|pineapple|cliffs|taro|waipio|cape|lahaina|kona|snapdragon 8).*")) h.family = "Snapdragon serie 8";
        else if (s.matches(".*(qualcomm|qcom|sm\\d{4}).*")) h.family = "Snapdragon";
        else if (s.matches(".*(tensor|gs101|gs201|zuma|zumapro|laguna|google).*")) h.family = "Google Tensor";
        else if (s.matches(".*(mediatek|mt6\\d{3}|dimensity).*")) h.family = "MediaTek";
        else if (s.matches(".*(exynos|s5e\\d{4}|samsung).*")) h.family = "Samsung Exynos";
        h.profile = Tuner.soc(h.soc + " " + Build.HARDWARE + " " + Build.BOARD + " " + Build.DEVICE);
        if (h.profile != null) h.family = "Snapdragon serie 8";
        // núcleos rápidos: cpu_capacity del kernel; si no, tipo de núcleo (CPU part); si no, frecuencia máxima
        h.topo = Tuner.readTopology(Runtime.getRuntime().availableProcessors());
        h.cores = h.topo.cores;
        h.bigCores = h.topo.fastCount();
        ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
        ((ActivityManager) ctx.getSystemService(ACTIVITY_SERVICE)).getMemoryInfo(mi);
        h.ramMb = mi.totalMem / (1024 * 1024);
        // GPU: nombre del driver OpenGL ES; Vulkan y OpenCL según el sistema
        h.gpu = glRenderer();
        h.vulkan = ctx.getPackageManager().hasSystemFeature("android.hardware.vulkan.version");
        for (String p : new String[]{"/vendor/lib64/libOpenCL.so", "/system/vendor/lib64/libOpenCL.so", "/system/lib64/libOpenCL.so"})
            if (new File(p).exists()) h.opencl = true;
        // NPU
        if (h.family.startsWith("Snapdragon") && (new File("/vendor/lib64/libcdsprpc.so").exists() || h.family.endsWith("8")))
            h.npu = "Hexagon de Qualcomm";
        else if (h.family.equals("Google Tensor")) h.npu = "TPU de Google";
        else if (h.family.equals("MediaTek") || new File("/vendor/lib64/libneuron_adapter.so").exists()) h.npu = "APU de MediaTek";
        else if (h.family.equals("Samsung Exynos")) h.npu = "NPU de Samsung";
        return h;
    }

    /** GL_RENDERER (p. ej. «Adreno (TM) 750», «Mali-G715») con un contexto EGL de 1×1 fuera de pantalla. */
    static String glRenderer() {
        EGLDisplay d = null;
        try {
            d = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY);
            int[] ver = new int[2];
            if (d == EGL14.EGL_NO_DISPLAY || !EGL14.eglInitialize(d, ver, 0, ver, 1)) return "";
            EGLConfig[] cfg = new EGLConfig[1];
            int[] n = new int[1];
            int[] attrs = {EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_PBUFFER_BIT, EGL14.EGL_NONE};
            if (!EGL14.eglChooseConfig(d, attrs, 0, cfg, 0, 1, n, 0) || n[0] == 0) return "";
            EGLContext c = EGL14.eglCreateContext(d, cfg[0], EGL14.EGL_NO_CONTEXT, new int[]{EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE}, 0);
            EGLSurface sf = EGL14.eglCreatePbufferSurface(d, cfg[0], new int[]{EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE}, 0);
            String r = "";
            if (EGL14.eglMakeCurrent(d, sf, sf, c)) {
                r = GLES20.glGetString(GLES20.GL_RENDERER);
                EGL14.eglMakeCurrent(d, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT);
            }
            EGL14.eglDestroySurface(d, sf);
            EGL14.eglDestroyContext(d, c);
            return r == null ? "" : r.trim();
        } catch (Throwable e) {
            return "";
        } finally {
            if (d != null && d != EGL14.EGL_NO_DISPLAY) EGL14.eglTerminate(d);
        }
    }

    /** Valor «  clave: valor» dentro de «seccion:» (YAML sencillo, sin comentarios ni comillas). */
    static String yamlValue(File f, String section, String key, String dflt) {
        try {
            boolean in = false;
            for (String l : readText(f).split("\n")) {
                if (!l.startsWith(" ") && !l.startsWith("#") && !l.trim().isEmpty()) in = l.startsWith(section + ":");
                else if (in && l.trim().startsWith(key + ":")) {
                    String v = l.trim().substring(key.length() + 1).replaceAll("#.*", "").replace("\"", "").replace("'", "").trim();
                    return v.isEmpty() ? dflt : v;
                }
            }
        } catch (IOException ignored) { }
        return dflt;
    }

    static String buildField(String name) {   // Build.SOC_* existe desde API 31
        try { Object v = Build.class.getField(name).get(null); return v == null ? "" : v.toString(); }
        catch (Exception e) { return ""; }
    }

    static long readLong(File f) {
        try (BufferedReader r = new BufferedReader(new FileReader(f))) {
            return Long.parseLong(r.readLine().trim());
        } catch (Exception e) { return 0; }
    }

    // 3 · modelo
    static class Model {
        String weights, mmproj = "";
        int ctx;
    }

    // (RAM mínima en MB, repos en orden, visión, contexto). Q4_0 primero: llama.cpp lo reempaqueta al
    // formato i8mm/dotprod de ARM al cargar y es la cuantización más rápida en Snapdragon y Tensor.
    static final Object[][] TIERS = {
            {11000, new String[]{"ggml-org/Qwen2.5-VL-7B-Instruct-GGUF", "unsloth/Qwen2.5-VL-7B-Instruct-GGUF"}, true, 32768},
            {7000, new String[]{"ggml-org/Qwen2.5-VL-3B-Instruct-GGUF", "unsloth/Qwen2.5-VL-3B-Instruct-GGUF"}, true, 32768},
            {0, new String[]{"Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF", "bartowski/Qwen2.5-Coder-1.5B-Instruct-GGUF"}, false, 32768},
    };
    static final String[] QUANTS = {"Q4_0", "Q4_K_M", "Q4_K_S", "IQ4_NL", "Q5_K_M", "Q8_0"};

    Model ensureModel(File dir, Hw hw) throws Exception {
        dir.mkdirs();
        File saved = new File(dir, "model.json");
        if (saved.exists()) {
            JSONObject j = new JSONObject(readText(saved));
            Model m = new Model();
            m.weights = j.getString("weights");
            m.mmproj = j.optString("mmproj", "");
            m.ctx = j.getInt("ctx");
            if (j.has("repo") && m.ctx == 8192 && hw.ctx() > 8192) {   // modelo de la app: contexto según la RAM
                m.ctx = hw.ctx();
                writeText(saved, j.put("ctx", m.ctx).toString());
            }
            if (new File(dir, m.weights).exists() && (m.mmproj.isEmpty() || new File(dir, m.mmproj).exists())) return m;
        }
        StringBuilder errors = new StringBuilder();
        for (Object[] t : TIERS) {
            if (hw.ramMb < (Integer) t[0]) continue;
            for (String repo : (String[]) t[1]) {
                try {
                    say("Buscando el modelo para tu móvil: " + repo);
                    JSONObject info = new JSONObject(httpText(HF + "/api/models/" + repo + "?blobs=true"));
                    JSONArray sib = info.getJSONArray("siblings");
                    JSONObject w = null, mm = null;
                    for (String q : QUANTS) {
                        for (int i = 0; i < sib.length(); i++) {
                            JSONObject s = sib.getJSONObject(i);
                            String n = s.getString("rfilename"), ln = n.toLowerCase(Locale.ROOT);
                            if (!ln.endsWith(".gguf") || ln.contains("mmproj") || ln.contains("-of-0")) continue;
                            if (ln.contains(q.toLowerCase(Locale.ROOT)) && (w == null || n.length() < w.getString("rfilename").length())) w = s;
                        }
                        if (w != null) break;
                    }
                    if (w == null) { errors.append(repo).append(": sin GGUF; "); continue; }
                    if ((Boolean) t[2]) {
                        for (int i = 0; i < sib.length(); i++) {
                            JSONObject s = sib.getJSONObject(i);
                            String ln = s.getString("rfilename").toLowerCase(Locale.ROOT);
                            if (!ln.contains("mmproj") || !ln.endsWith(".gguf")) continue;
                            int rank = ln.contains("f16") ? 0 : ln.contains("q8") ? 1 : 2;
                            int cur = mm == null ? 9 : (mm.getString("rfilename").toLowerCase(Locale.ROOT).contains("f16") ? 0
                                    : mm.getString("rfilename").toLowerCase(Locale.ROOT).contains("q8") ? 1 : 2);
                            if (rank < cur) mm = s;
                        }
                    }
                    Model m = new Model();
                    m.ctx = Math.min((Integer) t[3], hw.ctx());
                    m.weights = fetch(repo, w, dir);
                    if (mm != null) m.mmproj = fetch(repo, mm, dir);
                    JSONObject j = new JSONObject().put("weights", m.weights).put("mmproj", m.mmproj).put("ctx", m.ctx).put("repo", repo);
                    writeText(saved, j.toString());
                    return m;
                } catch (Exception e) {
                    errors.append(repo).append(": ").append(e.getMessage()).append("; ");
                    log("modelo " + repo, e);
                }
            }
        }
        throw new IOException("no se pudo descargar el modelo (¿hay conexión?). " + errors);
    }

    /** Descarga reanudable (.part + Range) y verificada con el SHA-256 que publica Hugging Face. */
    String fetch(String repo, JSONObject f, File dir) throws Exception {
        String rel = f.getString("rfilename");
        String name = new File(rel).getName();
        long size = f.optLong("size", -1);
        JSONObject lfs = f.optJSONObject("lfs");
        String sha = lfs != null ? lfs.optString("sha256", "") : "";
        File dest = new File(dir, name), part = new File(dir, name + ".part");
        if (dest.exists() && (size < 0 || dest.length() == size)) return name;
        if (size > 0 && dir.getUsableSpace() < size - part.length() + 300L * 1024 * 1024)
            throw new IOException("espacio insuficiente: hacen falta " + (size >> 20) + " MB");
        for (int attempt = 0; attempt < 6; attempt++) {
            long have = part.exists() ? part.length() : 0;
            if (size > 0 && have >= size) break;
            try {
                HttpURLConnection c = open(HF + "/" + repo + "/resolve/main/" + rel);
                if (have > 0) c.setRequestProperty("Range", "bytes=" + have + "-");
                int code = c.getResponseCode();
                if (code == 200 && have > 0) have = 0;          // el servidor no reanuda: empezar de nuevo
                else if (code != 200 && code != 206) throw new IOException("HTTP " + code);
                try (InputStream in = c.getInputStream(); RandomAccessFile out = new RandomAccessFile(part, "rw")) {
                    out.setLength(have);
                    out.seek(have);
                    byte[] buf = new byte[1 << 16];
                    long done = have, last = 0;
                    for (int n; (n = in.read(buf)) > 0; ) {
                        out.write(buf, 0, n);
                        done += n;
                        if (done - last > (4 << 20)) {
                            last = done;
                            progress = size > 0 ? (int) (done * 100 / size) : -1;
                            say("Descargando " + name + " · " + (done >> 20) + " / " + (size > 0 ? (size >> 20) : "?") + " MB");
                        }
                    }
                }
                break;
            } catch (IOException e) {
                log("descarga " + name, e);
                say("Conexión interrumpida, reintentando… (" + (attempt + 1) + "/6)");
                Thread.sleep(3000L * (attempt + 1));
            }
        }
        progress = -1;
        if (size > 0 && part.length() != size) throw new IOException(name + " incompleto");
        if (!sha.isEmpty()) {
            say("Verificando " + name + " (SHA-256)…");
            String got = sha256(part);
            if (!got.equalsIgnoreCase(sha)) {
                part.delete();
                throw new IOException(name + ": SHA-256 no coincide");
            }
        }
        if (!part.renameTo(dest)) throw new IOException("no se pudo guardar " + name);
        return name;
    }

    // 4 · configuración y procesos
    void writeConfig(File app, Hw hw, Model m) throws IOException {
        File cfg = new File(app, "config.yaml");
        String bin = new File(getApplicationInfo().nativeLibraryDir, "libllama_" + hw.variant() + ".so").getPath();
        StringBuilder out = new StringBuilder();
        for (String l : readText(cfg).split("\n", -1)) {
            String k = l.trim();
            if (k.startsWith("model_path:")) l = "  model_path: models/" + m.weights;
            else if (k.startsWith("mmproj_path:")) l = "  mmproj_path: " + (m.mmproj.isEmpty() ? "\"\"" : "models/" + m.mmproj);
            else if (k.startsWith("n_ctx:")) l = "  n_ctx: " + m.ctx;
            else if (k.startsWith("n_gpu_layers:")) l = "  n_gpu_layers: 0                 # Android: CPU (i8mm/dotprod)";
            else if (k.startsWith("server_bin:") || k.startsWith("threads:") || k.startsWith("extra_args:")) continue;
            else if (k.startsWith("mode:") && l.startsWith("  mode: auto")) l = "  mode: local                   # Android: sin namespaces";
            out.append(l).append('\n');
            if (k.startsWith("server_url:")) {
                out.append("  server_bin: ").append(bin).append('\n');
                out.append("  threads: ").append(hw.threads()).append('\n');
                out.append("  extra_args: ").append(new JSONArray(java.util.Arrays.asList(hw.extraArgs()))).append('\n');
            }
        }
        writeText(cfg, out.toString().replaceAll("\n+$", "\n"));
    }

    /** Lo que se ha detectado, para la WebUI (Configuración y barra de estado). */
    void writeHardware(File app, Hw hw, Model m) {
        try {
            JSONObject j = new JSONObject().put("platform", "android").put("summary", hw.summary())
                    .put("accelerator", hw.accelerator()).put("notes", hw.notes()).put("soc", hw.soc).put("family", hw.family)
                    .put("cores", hw.cores).put("fast_cores", hw.bigCores).put("threads", hw.threads()).put("ram_mb", hw.ramMb)
                    .put("cpu", hw.i8mm ? "i8mm" : "dotprod").put("gpu", hw.gpu).put("vulkan", hw.vulkan).put("opencl", hw.opencl)
                    .put("npu", hw.npu).put("backend", "cpu").put("ctx", m.ctx).put("accel", hw.accel)
                    .put("available", new JSONArray().put("cpu")).put("accel_note", hw.accelNote())
                    .put("soc_name", hw.profile != null ? hw.profile.name : "").put("core_layout", hw.profile != null ? hw.profile.cores : "")
                    .put("batch_threads", hw.batchThreads()).put("fast_core_list", hw.topo != null ? hw.topo.list() : "")
                    .put("fast_cores_by", hw.topo != null ? hw.topo.how : "")
                    .put("autotune", hw.tuned == null ? JSONObject.NULL : new JSONObject().put("threads", hw.tuned.t)
                            .put("batch_threads", hw.tuned.tb).put("batch_all_cores", hw.tuned.batchAll)
                            .put("prompt_tps", Math.round(hw.tuned.pp * 10) / 10.0).put("gen_tps", Math.round(hw.tuned.tg * 10) / 10.0)
                            .put("detail", hw.tuned.detail));
            new File(app, "data").mkdirs();
            writeText(new File(app, "data/hardware.json"), j.toString(2));
        } catch (Exception e) { log("hardware.json", e); }
    }

    /** El Python incluido (musl) busca DNS en ./etc//resolv.conf (Android no tiene /etc/resolv.conf). */
    void writeResolv(File app) {
        StringBuilder sb = new StringBuilder();
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            Network n = Build.VERSION.SDK_INT >= 23 ? cm.getActiveNetwork() : null;
            LinkProperties lp = n != null ? cm.getLinkProperties(n) : null;
            if (lp != null) for (InetAddress a : lp.getDnsServers()) sb.append("nameserver ").append(a.getHostAddress()).append('\n');
        } catch (Exception ignored) { }
        sb.append("nameserver 1.1.1.1\nnameserver 8.8.8.8\n");
        try {
            new File(app, "etc").mkdirs();
            writeText(new File(app, "etc/resolv.conf"), sb.toString());
        } catch (IOException ignored) { }
    }

    void startLlama(File app, Hw hw, Model m) throws Exception {
        if (httpOk("http://127.0.0.1:" + LLAMA_PORT + "/health")) return;
        say("Cargando el modelo en memoria…");
        llama = launchLlama(app, hw, m, true, hw.extraArgs());
    }

    /** Arranca llama-server y espera a /health. */
    Process launchLlama(File app, Hw hw, Model m, boolean vision, String[] extra) throws Exception {
        String bin = new File(getApplicationInfo().nativeLibraryDir, "libllama_" + hw.variant() + ".so").getPath();
        List<String> cmd = new ArrayList<>();
        String[] base = {bin, "-m", "models/" + m.weights, "--host", "127.0.0.1", "--port", "" + LLAMA_PORT,
                "-c", "" + m.ctx, "-ngl", "0", "-t", "" + hw.threads(), "--jinja"};
        for (String s : base) cmd.add(s);
        for (String s : extra) cmd.add(s);
        if (vision && !m.mmproj.isEmpty()) { cmd.add("--mmproj"); cmd.add("models/" + m.mmproj); }
        File logf = new File(app, "data/llama-server.log");
        logf.getParentFile().mkdirs();
        Process p = new ProcessBuilder(cmd).directory(app).redirectErrorStream(true)
                .redirectOutput(ProcessBuilder.Redirect.appendTo(logf)).start();
        for (int i = 0; i < 600; i++) {
            if (httpOk("http://127.0.0.1:" + LLAMA_PORT + "/health")) return p;
            if (!alive(p)) throw new IOException("llama-server se cerró al arrancar (ver data/llama-server.log): " + tail(logf));
            Thread.sleep(1000);
        }
        p.destroy();
        throw new IOException("llama-server no respondió a tiempo");
    }

    static void stop(Process p) {
        if (p == null) return;
        p.destroy();
        try { p.waitFor(); } catch (InterruptedException ignored) { }
    }

    /**
     * Autoajuste (una vez por móvil y modelo; android.autotune: auto | off | again): arranca llama-server con unas
     * pocas combinaciones de hilos, mide lectura de prompt y generación, y se queda con la más rápida. Sin el
     * mmproj (no hace falta para medir) y con contexto corto, para que cada prueba cargue rápido.
     */
    void autotune(File app, Hw hw, Model m) {
        File cfg = new File(app, "config.yaml"), saved = new File(app, "data/tuning.json");
        String mode = yamlValue(cfg, "android", "autotune", "auto");
        if ("off".equals(mode)) return;
        String key = hw.soc + "|" + hw.cores + "|" + hw.topo.list() + "|" + m.weights + "|" + hw.variant();
        try {
            if (!"again".equals(mode) && saved.exists()) {
                JSONObject j = new JSONObject(readText(saved));
                if (key.equals(j.optString("key"))) {
                    Tuner.Result r = new Tuner.Result();
                    r.t = j.getInt("threads"); r.tb = j.getInt("batch_threads"); r.batchAll = j.optBoolean("batch_all_cores");
                    r.pp = j.optDouble("prompt_tps", 0); r.tg = j.optDouble("gen_tps", 0); r.detail = j.optString("detail");
                    hw.tuned = r;
                    return;
                }
            }
            if (httpOk("http://127.0.0.1:" + LLAMA_PORT + "/health")) return;   // ya hay uno en marcha: no tocar
            List<Tuner.Trial> plan = Tuner.plan(hw.topo);
            Model small = new Model();
            small.weights = m.weights; small.mmproj = ""; small.ctx = 2048;
            int i = 0;
            for (Tuner.Trial t : plan) {
                i++;
                say("Ajustando la IA a tu procesador (solo la primera vez) · prueba " + i + "/" + plan.size());
                Hw h = hw;
                Tuner.Result fixed = new Tuner.Result();
                fixed.t = t.t; fixed.tb = t.tb; fixed.batchAll = t.batchAll;
                h.tuned = fixed;
                Process p = null;
                try {
                    p = launchLlama(app, h, small, false, h.extraArgs());
                    Tuner.bench("http://127.0.0.1:" + LLAMA_PORT, 8);          // calentar cachés y frecuencias
                    double[] r = Tuner.bench("http://127.0.0.1:" + LLAMA_PORT, 48);
                    t.pp = r[0]; t.tg = r[1];
                } catch (Exception e) {
                    log("autoajuste " + t, e);
                } finally {
                    stop(p);
                }
            }
            Tuner.Result best = Tuner.choose(plan, hw.topo);
            hw.tuned = best.tg > 0 ? best : null;
            if (hw.tuned == null) return;
            new File(app, "data").mkdirs();
            writeText(saved, new JSONObject().put("key", key).put("threads", best.t).put("batch_threads", best.tb)
                    .put("batch_all_cores", best.batchAll).put("prompt_tps", best.pp).put("gen_tps", best.tg)
                    .put("detail", best.detail).put("app_version", VERSION).toString(2));
            if ("again".equals(mode)) setYaml(cfg, "android", "autotune", "auto");
        } catch (Exception e) {
            hw.tuned = null;
            log("autoajuste", e);
        }
    }

    /** Cambia «  clave: valor» dentro de «seccion:» conservando el comentario de la línea. */
    static void setYaml(File f, String section, String key, String value) throws IOException {
        StringBuilder out = new StringBuilder();
        boolean in = false;
        for (String l : readText(f).split("\n", -1)) {
            if (!l.startsWith(" ") && !l.startsWith("#") && !l.trim().isEmpty()) in = l.startsWith(section + ":");
            else if (in && l.trim().startsWith(key + ":")) {
                int c = l.indexOf('#');
                String indent = l.substring(0, l.indexOf(key));
                l = indent + key + ": " + value + (c > 0 ? "   " + l.substring(c) : "");
            }
            out.append(l).append('\n');
        }
        writeText(f, out.toString().replaceAll("\n+$", "\n"));
    }

    void startPython(File home, File app) throws Exception {
        if (httpOk("http://127.0.0.1:" + UI_PORT + "/api/status")) return;
        say("Arrancando CodeForge…");
        File py = new File(home, "py");
        String exe = new File(getApplicationInfo().nativeLibraryDir, "libpython.so").getPath();
        ProcessBuilder pb = new ProcessBuilder(exe, "-m", "codeforge", "webui", "--port", "" + UI_PORT).directory(app);
        java.util.Map<String, String> env = pb.environment();
        env.put("HOME", app.getPath());
        env.put("TMPDIR", getCacheDir().getPath());
        env.put("PYTHONHOME", py.getPath());
        env.put("PYTHONPATH", new File(py, "site-packages").getPath() + ":" + app.getPath());
        env.put("PYTHONUNBUFFERED", "1");
        env.put("SSL_CERT_FILE", new File(py, "site-packages/certifi/cacert.pem").getPath());
        env.put("LANG", "C.UTF-8");
        env.put("PATH", getApplicationInfo().nativeLibraryDir + ":/system/bin:/system/xbin");
        File logf = new File(app, "data/webui.log");
        python = pb.redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.appendTo(logf)).start();
        for (int i = 0; i < 120; i++) {
            if (httpOk("http://127.0.0.1:" + UI_PORT + "/api/status")) return;
            if (!alive(python)) throw new IOException("CodeForge se cerró al arrancar (ver data/webui.log): " + tail(logf));
            Thread.sleep(500);
        }
        throw new IOException("la WebUI no respondió a tiempo");
    }

    // ------------------------------------------------------------------ utilidades
    static boolean alive(Process p) {
        try { p.exitValue(); return false; } catch (IllegalThreadStateException e) { return true; }
    }

    static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        c.setInstanceFollowRedirects(true);
        c.setRequestProperty("User-Agent", "CodeForge-Android/" + VERSION);
        return c;
    }

    static String httpText(String url) throws IOException {
        HttpURLConnection c = open(url);
        if (c.getResponseCode() != 200) throw new IOException("HTTP " + c.getResponseCode());
        try (InputStream in = c.getInputStream()) { return new String(readAll(in), "UTF-8"); }
    }

    static boolean httpOk(String url) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(1000);
            c.setReadTimeout(2000);
            return c.getResponseCode() == 200;
        } catch (IOException e) { return false; }
    }

    static String sha256(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new FileInputStream(f)) {
            byte[] b = new byte[1 << 20];
            for (int n; (n = in.read(b)) > 0; ) md.update(b, 0, n);
        }
        StringBuilder sb = new StringBuilder();
        for (byte x : md.digest()) sb.append(String.format("%02x", x));
        return sb.toString();
    }

    static byte[] readAll(InputStream in) throws IOException {
        java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
        byte[] b = new byte[1 << 16];
        for (int n; (n = in.read(b)) > 0; ) bo.write(b, 0, n);
        return bo.toByteArray();
    }

    static String readText(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) { return new String(readAll(in), "UTF-8"); }
    }

    static void writeText(File f, String s) throws IOException {
        try (OutputStream o = new FileOutputStream(f)) { o.write(s.getBytes("UTF-8")); }
    }

    static String tail(File f) {
        try {
            String s = readText(f);
            return s.substring(Math.max(0, s.length() - 600));
        } catch (IOException e) { return ""; }
    }

    static void copy(InputStream in, File dest) throws IOException {
        dest.getParentFile().mkdirs();
        try (InputStream i = in; OutputStream o = new FileOutputStream(dest)) {
            byte[] b = new byte[1 << 16];
            for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
        }
    }

    static void unzip(InputStream in, File dir) throws IOException {
        String root = dir.getCanonicalPath() + File.separator;
        try (ZipInputStream z = new ZipInputStream(in)) {
            byte[] b = new byte[1 << 16];
            for (ZipEntry e; (e = z.getNextEntry()) != null; ) {
                File f = new File(dir, e.getName());
                if (!f.getCanonicalPath().startsWith(root)) throw new IOException("ruta no válida en zip: " + e.getName());
                if (e.isDirectory()) { f.mkdirs(); continue; }
                if (f.exists() && e.getName().matches("(config\\.yaml)")) continue;   // conservar la del usuario
                f.getParentFile().mkdirs();
                try (OutputStream o = new FileOutputStream(f)) {
                    for (int n; (n = z.read(b)) > 0; ) o.write(b, 0, n);
                }
            }
        }
    }

    static void deleteTree(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        f.delete();
    }

    void log(String where, Throwable e) {
        try (FileOutputStream o = new FileOutputStream(new File(getFilesDir(), "app-errors.log"), true)) {
            o.write((where + ": " + e + "\n").getBytes("UTF-8"));
        } catch (IOException ignored) { }
    }
}
