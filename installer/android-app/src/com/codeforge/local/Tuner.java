package com.codeforge.local;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Ajuste fino para la familia Snapdragon 8 (865/870/888, 8 Gen 1 … 8 Elite Gen 5) y otros ARM64 big.LITTLE.
 * Solo usa java.* para poder probarse fuera de Android (TunerTest).
 *
 *  · Topología: qué núcleos son rápidos (cpu_capacity del kernel, tipo de núcleo ARM o frecuencia máxima)
 *    y cuáles son los «prime»; máscara de afinidad para llama-server (-C / -Cb).
 *  · Perfil por SoC: nombre comercial, distribución de núcleos y ancho de banda de memoria (para notas y para
 *    estimar velocidades).
 *  · Autoajuste: la primera vez que se usa un modelo en un móvil, prueba unas pocas combinaciones de hilos
 *    (generación: -t; lectura del prompt: -tb) y se queda con la más rápida medida de verdad.
 */
public class Tuner {

    // ------------------------------------------------------------------ perfiles de SoC
    static final class Soc {
        final String model, name, cores; final int bwGBs; final boolean armv9;
        Soc(String model, String name, String cores, int bwGBs, boolean armv9) {
            this.model = model; this.name = name; this.cores = cores; this.bwGBs = bwGBs; this.armv9 = armv9;
        }
    }

    /** Modelo (Build.SOC_MODEL) o nombre de plataforma → perfil. Ancho de banda teórico de la LPDDR en GB/s. */
    static final Object[][] SOCS = {
            {"SM8850|canoe", new Soc("SM8850", "Snapdragon 8 Elite Gen 5", "2 Oryon prime + 6 Oryon", 85, true)},
            {"SM8845", new Soc("SM8845", "Snapdragon 8 Gen 5", "2 Oryon prime + 6 Oryon", 77, true)},
            {"SM8750|sun", new Soc("SM8750", "Snapdragon 8 Elite", "2 Oryon prime + 6 Oryon", 85, true)},
            {"SM8735", new Soc("SM8735", "Snapdragon 8s Gen 4", "1 X4 + 3 A720 + 2 A720 + 2 A720", 68, true)},
            {"SM8650|pineapple", new Soc("SM8650", "Snapdragon 8 Gen 3", "1 X4 + 5 A720 + 2 A520", 77, true)},
            {"SM8635|cliffs", new Soc("SM8635", "Snapdragon 8s Gen 3", "1 X4 + 4 A720 + 3 A520", 68, true)},
            {"SM8550|kalama", new Soc("SM8550", "Snapdragon 8 Gen 2", "1 X3 + 4 A715/A710 + 3 A510", 68, true)},
            {"SM8475|cape", new Soc("SM8475", "Snapdragon 8+ Gen 1", "1 X2 + 3 A710 + 4 A510", 51, true)},
            {"SM8450|taro|waipio", new Soc("SM8450", "Snapdragon 8 Gen 1", "1 X2 + 3 A710 + 4 A510", 51, true)},
            {"SM8350|lahaina", new Soc("SM8350", "Snapdragon 888", "1 X1 + 3 A78 + 4 A55", 51, false)},
            {"SM8250|kona", new Soc("SM8250", "Snapdragon 865/870", "1 A77 + 3 A77 + 4 A55", 44, false)},
    };

    static Soc soc(String text) {
        String s = text == null ? "" : text;
        for (Object[] o : SOCS)
            if (Pattern.compile("(?i)(^|[^a-z0-9])(" + o[0] + ")([^a-z0-9]|$)").matcher(s).find()) return (Soc) o[1];
        return null;
    }

    // ------------------------------------------------------------------ topología
    /** Núcleos de eficiencia de ARM: Cortex-A53, A35, A55, A510, A520 (CPU part, implementador 0x41). */
    static final String[] LITTLE_PARTS = {"0xd03", "0xd04", "0xd05", "0xd46", "0xd80"};

    static final class Topo {
        int cores;
        boolean[] fast;      // núcleos que conviene usar para IA
        boolean[] prime;     // los de frecuencia máxima
        String how = "";     // cómo se ha decidido (para hardware.json)

        int fastCount() { int n = 0; for (boolean b : fast) if (b) n++; return n; }
        int primeCount() { int n = 0; for (boolean b : prime) if (b) n++; return n; }

        String mask(boolean onlyFast) {
            long m = 0;
            for (int i = 0; i < cores && i < 63; i++) if (!onlyFast || fast[i]) m |= 1L << i;
            return "0x" + Long.toHexString(m);
        }

        String list() {
            StringBuilder s = new StringBuilder();
            for (int i = 0; i < cores; i++) if (fast[i]) s.append(s.length() == 0 ? "" : ",").append(i);
            return s.toString();
        }
    }

    /**
     * @param cpuinfo   contenido de /proc/cpuinfo
     * @param capacity  cpu_capacity de cada núcleo (0 = desconocido)
     * @param maxFreq   cpuinfo_max_freq de cada núcleo (0 = desconocido)
     */
    static Topo topology(String cpuinfo, long[] capacity, long[] maxFreq, int nCores) {
        Topo t = new Topo();
        t.cores = Math.max(1, Math.max(nCores, Math.max(capacity.length, maxFreq.length)));
        t.fast = new boolean[t.cores];
        t.prime = new boolean[t.cores];
        // tipo de núcleo por procesador
        Boolean[] little = new Boolean[t.cores];
        int cur = -1; String impl = "";
        for (String l : cpuinfo.split("\n")) {
            int c = l.indexOf(':');
            if (c < 0) continue;
            String k = l.substring(0, c).trim(), v = l.substring(c + 1).trim();
            if (k.equals("processor")) { try { cur = Integer.parseInt(v); } catch (NumberFormatException e) { cur = -1; } }
            else if (k.equals("CPU implementer")) impl = v;
            else if (k.equals("CPU part") && cur >= 0 && cur < t.cores) {
                boolean lit = false;
                if ("0x41".equalsIgnoreCase(impl)) for (String p : LITTLE_PARTS) if (p.equalsIgnoreCase(v)) lit = true;
                little[cur] = lit;
            }
        }
        long capMax = 0, fMax = 0;
        for (long x : capacity) capMax = Math.max(capMax, x);
        for (long x : maxFreq) fMax = Math.max(fMax, x);
        boolean haveCap = capMax > 0 && count(capacity, 1) == t.cores;
        boolean haveParts = true;
        for (Boolean b : little) if (b == null) haveParts = false;
        for (int i = 0; i < t.cores; i++) {
            boolean f;
            if (haveCap) f = capacity[i] * 100 >= capMax * 45;                 // A510/A520 rondan 250-400 de 1024
            else if (haveParts) f = !little[i];
            else if (fMax > 0 && i < maxFreq.length) f = maxFreq[i] * 10 >= fMax * 8;
            else f = true;
            if (haveCap && haveParts && little[i]) f = false;                   // un A5xx nunca cuenta como rápido
            t.fast[i] = f;
            t.prime[i] = fMax > 0 && i < maxFreq.length ? maxFreq[i] * 100 >= fMax * 98
                    : haveCap && capacity[i] == capMax;
        }
        t.how = haveCap ? "cpu_capacity" : haveParts ? "tipo de núcleo" : fMax > 0 ? "frecuencia" : "todos";
        if (t.fastCount() == 0) { java.util.Arrays.fill(t.fast, true); t.how = "todos"; }
        return t;
    }

    static int count(long[] a, long min) { int n = 0; for (long x : a) if (x >= min) n++; return n; }

    static Topo readTopology(int nCores) {
        String info = "";
        try { info = Engine.readText(new File("/proc/cpuinfo")); } catch (IOException ignored) { }
        List<Long> cap = new ArrayList<>(), freq = new ArrayList<>();
        for (int i = 0; i < 64; i++) {
            File d = new File("/sys/devices/system/cpu/cpu" + i);
            if (!d.exists()) break;
            cap.add(readLong(new File(d, "cpu_capacity")));
            freq.add(readLong(new File(d, "cpufreq/cpuinfo_max_freq")));
        }
        return topology(info, toArr(cap), toArr(freq), Math.max(nCores, cap.size()));
    }

    static long[] toArr(List<Long> l) { long[] a = new long[l.size()]; for (int i = 0; i < a.length; i++) a[i] = l.get(i); return a; }

    static long readLong(File f) {
        try (BufferedReader r = new BufferedReader(new FileReader(f))) { return Long.parseLong(r.readLine().trim()); }
        catch (Exception e) { return 0; }
    }

    // ------------------------------------------------------------------ autoajuste
    /** Una prueba: hilos de generación (-t), de lectura del prompt (-tb) y si la lectura usa también los núcleos lentos. */
    static final class Trial {
        final int t, tb; final boolean batchAll;
        double pp, tg;     // tokens/s medidos (prompt, generación)
        Trial(int t, int tb, boolean batchAll) { this.t = t; this.tb = tb; this.batchAll = batchAll; }
        public String toString() { return "t=" + t + " tb=" + tb + (batchAll ? " (todos los núcleos)" : ""); }
    }

    /**
     * Combinaciones a probar. Generación (limitada por la memoria): todos los rápidos, uno menos y, con 6 o más,
     * dos menos. Prompt (limitado por cálculo): los rápidos y, si hay núcleos lentos, todos (ggml reparte el
     * trabajo por trozos, así que los lentos pueden sumar).
     */
    static List<Trial> plan(Topo t) {
        int fast = Math.max(1, t.fastCount());
        LinkedHashSet<Integer> tg = new LinkedHashSet<>();
        tg.add(fast);
        if (fast >= 3) tg.add(fast - 1);
        if (fast >= 6) tg.add(fast - 2);
        List<Integer> tgl = new ArrayList<>(tg);
        List<Trial> out = new ArrayList<>();
        boolean slow = t.cores > fast;
        int runs = Math.max(tgl.size(), slow ? 2 : 1);
        for (int i = 0; i < runs; i++) {
            boolean all = slow && i == 1;
            out.add(new Trial(tgl.get(Math.min(i, tgl.size() - 1)), all ? t.cores : fast, all));
        }
        return out;
    }

    static final class Result {
        int t, tb; boolean batchAll; double pp, tg;
        String detail = "";
    }

    /** Elige -t por la mejor generación y -tb por la mejor lectura del prompt (empate → menos hilos, menos calor). */
    static Result choose(List<Trial> trials, Topo topo) {
        Result r = new Result();
        Trial bt = null, bp = null;
        for (Trial x : trials) {
            if (x.tg > 0 && (bt == null || x.tg > bt.tg * 1.03 || (x.tg >= bt.tg * 0.97 && x.t < bt.t))) bt = x;
            if (x.pp > 0 && (bp == null || x.pp > bp.pp * 1.03 || (x.pp >= bp.pp * 0.97 && x.tb < bp.tb))) bp = x;
        }
        int fast = Math.max(1, topo.fastCount());
        r.t = bt != null ? bt.t : fast;
        r.tg = bt != null ? bt.tg : 0;
        r.tb = bp != null ? bp.tb : fast;
        r.batchAll = bp != null && bp.batchAll;
        r.pp = bp != null ? bp.pp : 0;
        StringBuilder d = new StringBuilder();
        for (Trial x : trials)
            d.append(String.format(Locale.ROOT, "%s → prompt %.1f t/s, generación %.1f t/s; ", x, x.pp, x.tg));
        r.detail = d.toString().trim();
        return r;
    }

    /** Texto fijo de ~200 tokens (código) para medir. */
    static final String PROMPT;
    static {
        StringBuilder b = new StringBuilder("Explain what this Python code does, then improve it.\n\n");
        for (int i = 0; i < 6; i++)
            b.append("def step_").append(i).append("(items, limit=").append(10 + i).append("):\n")
             .append("    result = []\n    for n, item in enumerate(items):\n")
             .append("        if n >= limit:\n            break\n        result.append(item * ").append(i + 2).append(")\n")
             .append("    return result\n\n");
        PROMPT = b.toString();
    }

    /** Mide una vez contra un llama-server ya cargado: devuelve {prompt t/s, generación t/s}. */
    static double[] bench(String baseUrl, int nPredict) throws IOException {
        String body = "{\"prompt\":" + jsonString(PROMPT) + ",\"n_predict\":" + nPredict
                + ",\"temperature\":0,\"ignore_eos\":true,\"cache_prompt\":false,\"stream\":false}";
        HttpURLConnection c = (HttpURLConnection) new URL(baseUrl + "/completion").openConnection();
        c.setConnectTimeout(5000);
        c.setReadTimeout(180000);
        c.setDoOutput(true);
        c.setRequestMethod("POST");
        c.setRequestProperty("Content-Type", "application/json");
        try (OutputStream o = c.getOutputStream()) { o.write(body.getBytes("UTF-8")); }
        if (c.getResponseCode() != 200) throw new IOException("HTTP " + c.getResponseCode());
        String r;
        try (InputStream in = c.getInputStream()) { r = new String(Engine.readAll(in), "UTF-8"); }
        return new double[]{num(r, "prompt_per_second"), num(r, "predicted_per_second")};
    }

    static double num(String json, String key) {
        Matcher m = Pattern.compile("\"" + key + "\"\\s*:\\s*([-0-9.eE+]+)").matcher(json);
        return m.find() ? Double.parseDouble(m.group(1)) : 0;
    }

    static String jsonString(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char ch : s.toCharArray()) {
            if (ch == '"' || ch == '\\') b.append('\\').append(ch);
            else if (ch == '\n') b.append("\\n");
            else if (ch < 0x20) b.append(String.format("\\u%04x", (int) ch));
            else b.append(ch);
        }
        return b.append('"').toString();
    }

    /** Velocidad de generación esperable (t/s) por ancho de banda: ~60 % del teórico entre el tamaño del modelo. */
    static double expectedTg(Soc s, long modelBytes) {
        if (s == null || modelBytes <= 0) return 0;
        return s.bwGBs * 0.6 * 1e9 / modelBytes;
    }
}
