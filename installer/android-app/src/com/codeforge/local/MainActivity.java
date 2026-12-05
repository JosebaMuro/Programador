package com.codeforge.local;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.view.View;

/** Pantalla de arranque (progreso de instalación/descarga) y, cuando todo está listo, la WebUI de CodeForge. */
public class MainActivity extends Activity {
    static final String UI = "http://127.0.0.1:" + Engine.UI_PORT + "/";
    static final int BG = Color.rgb(20, 19, 17), INK = Color.rgb(238, 235, 230),
            MUTE = Color.rgb(163, 157, 148), ACCENT = Color.rgb(227, 122, 67);

    final Handler ui = new Handler(Looper.getMainLooper());
    LinearLayout panel;
    TextView status, hw;
    ProgressBar bar;
    Button retry;
    WebView web;
    ValueCallback<Uri[]> fileCallback;
    boolean polling;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 2);
        panel = buildPanel();
        setContentView(panel);
        startEngine();
    }

    void startEngine() {
        Intent i = new Intent(this, Engine.class);
        try {   // API 26+: startForegroundService (por reflexión; se compila contra android.jar 23)
            getClass().getMethod("startForegroundService", Intent.class).invoke(this, i);
        } catch (Exception e) {
            startService(i);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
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
        if (web != null && web.getParent() != null && web.canGoBack()) web.goBack();
        else moveTaskToBack(true);   // CodeForge sigue en segundo plano (notificación)
    }

    void poll() {
        if (!polling) return;
        status.setText(Engine.status);
        hw.setText(Engine.hwSummary);
        bar.setIndeterminate(Engine.progress < 0);
        if (Engine.progress >= 0) bar.setProgress(Engine.progress);
        retry.setVisibility(Engine.failed ? View.VISIBLE : View.GONE);
        bar.setVisibility(Engine.failed ? View.GONE : View.VISIBLE);
        if (Engine.ready) {
            showWeb();
            return;
        }
        ui.postDelayed(new Runnable() { public void run() { poll(); } }, 500);
    }

    LinearLayout buildPanel() {
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER_VERTICAL);
        int p = dp(28);
        col.setPadding(p, p, p, p);
        col.setBackgroundColor(BG);
        TextView title = text("CodeForge", 32, ACCENT);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        col.addView(title);
        col.addView(text("Programador autónomo 100 % local, en tu móvil y sin nube.", 15, MUTE));
        hw = text("", 13, MUTE);
        hw.setPadding(0, dp(18), 0, 0);
        col.addView(hw);
        status = text("Preparando…", 16, INK);
        status.setPadding(0, dp(24), 0, dp(10));
        col.addView(status);
        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        col.addView(bar);
        col.addView(text("La primera vez descarga el modelo de IA (1-6 GB, según la memoria del móvil). "
                + "Usa wifi. Después funciona sin conexión.", 13, MUTE));
        retry = new Button(this);
        retry.setText("Reintentar");
        retry.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                stopService(new Intent(MainActivity.this, Engine.class));
                Engine.failed = false;
                Engine.status = "Reintentando…";
                startEngine();
            }
        });
        col.addView(retry);
        return col;
    }

    void showWeb() {
        if (web == null) {
            web = new WebView(this);
            WebSettings s = web.getSettings();
            s.setJavaScriptEnabled(true);
            s.setDomStorageEnabled(true);
            web.setBackgroundColor(BG);
            web.setWebViewClient(new WebViewClient() {
                @Override
                public boolean shouldOverrideUrlLoading(WebView v, String url) {
                    if (url.startsWith(UI)) return false;
                    try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception ignored) { }
                    return true;
                }
            });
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
        if (web.getParent() == null) setContentView(web);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == 1 && fileCallback != null) {
            fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(res, data));
            fileCallback = null;
        }
    }

    TextView text(String s, int sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        return t;
    }

    int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density + 0.5f); }
}
