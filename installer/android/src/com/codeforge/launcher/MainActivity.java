package com.codeforge.launcher;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;

/**
 * Lanzador de CodeForge para Android.
 *
 * CodeForge (Python + llama-server) se ejecuta en Termux. Esta app:
 *  1. sirve en 127.0.0.1:8765 el instalador de Android que lleva dentro (assets/cf.sh) y un
 *     script de arranque (assets/go.sh), de modo que en Termux basta pegar UNA línea;
 *  2. muestra la WebUI de CodeForge (127.0.0.1:7860) dentro de la app en cuanto está en marcha.
 */
public class MainActivity extends Activity {
    static final int PORT = 8765;
    static final String UI = "http://127.0.0.1:7860/";
    static final String CMD = "curl -fsS 127.0.0.1:8765/go | sh";
    static final String TERMUX = "com.termux";
    static final String FDROID = "https://f-droid.org/packages/com.termux/";
    static final int BG = Color.rgb(20, 19, 17), SURFACE = Color.rgb(40, 37, 33), INK = Color.rgb(238, 235, 230),
            MUTE = Color.rgb(163, 157, 148), ACCENT = Color.rgb(227, 122, 67);
    static boolean serverStarted;

    final Handler ui = new Handler(Looper.getMainLooper());
    WebView web;
    ScrollView panel;
    TextView status;
    Button termuxBtn;
    boolean showingWeb, autoOpened, polling;
    ValueCallback<Uri[]> fileCallback;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        startServer(getApplicationContext());
        panel = buildPanel();
        setContentView(panel);
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshTermux();
        polling = true;
        poll();
    }

    @Override
    protected void onPause() {
        super.onPause();
        polling = false;
    }

    @Override
    public void onBackPressed() {
        if (showingWeb) {
            if (web.canGoBack()) web.goBack();
            else showPanel();
        } else {
            super.onBackPressed();
        }
    }

    // ------------------------------------------------------------------ interfaz
    ScrollView buildPanel() {
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        int p = dp(24);
        col.setPadding(p, dp(40), p, p);
        col.setBackgroundColor(BG);

        TextView title = text("CodeForge", 30, ACCENT);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        col.addView(title);
        col.addView(text("Programador autónomo 100 % local. Se ejecuta en Termux, en tu móvil, sin nube.", 15, MUTE));
        status = text("Comprobando…", 15, INK);
        status.setPadding(0, dp(18), 0, dp(6));
        col.addView(status);

        col.addView(step("1 · Termux"));
        termuxBtn = button("", new View.OnClickListener() {
            public void onClick(View v) { open(FDROID); }
        });
        col.addView(termuxBtn);
        col.addView(text("Instálalo desde F-Droid (la versión de Google Play está desactualizada).", 13, MUTE));

        col.addView(step("2 · Pega esta línea en Termux"));
        col.addView(text("La primera vez instala CodeForge (Python, llama.cpp y el modelo adecuado a tu móvil; "
                + "tarda unos minutos y descarga 1–2 GB). Después solo lo arranca.", 13, MUTE));
        TextView cmd = text(CMD, 15, INK);
        cmd.setTypeface(Typeface.MONOSPACE);
        cmd.setTextIsSelectable(true);
        cmd.setBackgroundColor(SURFACE);
        cmd.setPadding(dp(12), dp(12), dp(12), dp(12));
        col.addView(cmd, margins(dp(8)));
        col.addView(button("Copiar y abrir Termux", new View.OnClickListener() {
            public void onClick(View v) { copyAndOpenTermux(); }
        }));

        col.addView(step("3 · Usar CodeForge"));
        col.addView(button("Abrir CodeForge", new View.OnClickListener() {
            public void onClick(View v) { showWeb(); }
        }));
        col.addView(text("Se abre solo en cuanto CodeForge está en marcha. Mantén Termux abierto en segundo plano "
                + "mientras lo usas.", 13, MUTE));

        ScrollView sv = new ScrollView(this);
        sv.setBackgroundColor(BG);
        sv.addView(col);
        return sv;
    }

    TextView text(String s, int sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setLineSpacing(0, 1.2f);
        return t;
    }

    TextView step(String s) {
        TextView t = text(s, 18, INK);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0, dp(26), 0, dp(6));
        return t;
    }

    Button button(String label, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(Color.rgb(27, 14, 6));
        b.setBackgroundColor(ACCENT);
        b.setOnClickListener(l);
        b.setLayoutParams(margins(dp(6)));
        return b;
    }

    LinearLayout.LayoutParams margins(int vertical) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, vertical, 0, vertical);
        return lp;
    }

    int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    void refreshTermux() {
        boolean has = termuxInstalled();
        termuxBtn.setText(has ? "Termux instalado ✓" : "Instalar Termux (F-Droid)");
        termuxBtn.setEnabled(!has);
        termuxBtn.setAlpha(has ? 0.5f : 1f);
    }

    boolean termuxInstalled() {
        try {
            getPackageManager().getPackageInfo(TERMUX, 0);
            return true;
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }

    void copyAndOpenTermux() {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        cm.setPrimaryClip(ClipData.newPlainText("CodeForge", CMD));
        if (!termuxInstalled()) {
            Toast.makeText(this, "Línea copiada. Instala antes Termux (paso 1).", Toast.LENGTH_LONG).show();
            return;
        }
        Toast.makeText(this, "Línea copiada: mantén pulsado en Termux y elige «Pegar».", Toast.LENGTH_LONG).show();
        Intent i = getPackageManager().getLaunchIntentForPackage(TERMUX);
        if (i != null) startActivity(i);
    }

    void open(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, url, Toast.LENGTH_LONG).show();
        }
    }

    // ------------------------------------------------------------------ WebUI
    void showWeb() {
        if (web == null) {
            web = new WebView(this);
            WebSettings s = web.getSettings();
            s.setJavaScriptEnabled(true);
            s.setDomStorageEnabled(true);
            web.setBackgroundColor(BG);
            web.setWebViewClient(new WebViewClient());
            web.setWebChromeClient(new WebChromeClient() {
                @Override
                public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
                    if (fileCallback != null) fileCallback.onReceiveValue(null);
                    fileCallback = cb;
                    try {
                        startActivityForResult(params.createIntent(), 1);
                    } catch (Exception e) {
                        fileCallback = null;
                        return false;
                    }
                    return true;
                }
            });
            web.loadUrl(UI);
        }
        setContentView(web);
        showingWeb = true;
    }

    void showPanel() {
        setContentView(panel);
        showingWeb = false;
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == 1 && fileCallback != null) {
            fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileCallback = null;
        }
    }

    /** Cada 2 s comprueba si la WebUI responde; la abre sola la primera vez. */
    void poll() {
        if (!polling) return;
        new Thread(new Runnable() {
            public void run() {
                final boolean up = webuiUp();
                ui.post(new Runnable() {
                    public void run() {
                        status.setText(up ? "● CodeForge está en marcha" : "○ CodeForge no está en marcha: sigue los pasos 1 y 2");
                        status.setTextColor(up ? Color.rgb(95, 184, 134) : MUTE);
                        if (up && !autoOpened && !showingWeb) {
                            autoOpened = true;
                            showWeb();
                        }
                        if (polling) ui.postDelayed(new Runnable() { public void run() { poll(); } }, 2000);
                    }
                });
            }
        }).start();
    }

    static boolean webuiUp() {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(UI + "api/status").openConnection();
            c.setConnectTimeout(800);
            c.setReadTimeout(1500);
            int code = c.getResponseCode();
            c.disconnect();
            return code == 200;
        } catch (IOException e) {
            return false;
        }
    }

    // ------------------------------------------------------------------ servidor local del instalador
    static synchronized void startServer(final Context ctx) {
        if (serverStarted) return;
        serverStarted = true;
        new Thread(new Runnable() {
            public void run() {
                try {
                    ServerSocket ss = new ServerSocket(PORT, 8, InetAddress.getByName("127.0.0.1"));
                    while (true) {
                        final Socket s = ss.accept();
                        new Thread(new Runnable() {
                            public void run() { serve(ctx, s); }
                        }).start();
                    }
                } catch (IOException e) {
                    serverStarted = false;  // puerto ocupado: lo sirve otra instancia o se reintenta al volver
                }
            }
        }).start();
    }

    static void serve(Context ctx, Socket s) {
        try {
            s.setSoTimeout(15000);
            BufferedReader r = new BufferedReader(new InputStreamReader(s.getInputStream(), "UTF-8"));
            String first = r.readLine();
            String line;
            while ((line = r.readLine()) != null && line.length() > 0) { /* cabeceras */ }
            String[] parts = first == null ? new String[0] : first.split(" ");
            String path = parts.length > 1 ? parts[1] : "";
            String asset = "/go".equals(path) ? "go.sh" : "/cf.sh".equals(path) ? "cf.sh" : null;
            OutputStream out = s.getOutputStream();
            if (asset == null) {
                out.write("HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n".getBytes("UTF-8"));
            } else {
                out.write("HTTP/1.0 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n"
                        .getBytes("UTF-8"));
                InputStream in = ctx.getAssets().open(asset);
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                in.close();
            }
            out.flush();
        } catch (IOException ignored) {
        } finally {
            try {
                s.close();
            } catch (IOException ignored) {
            }
        }
    }
}
