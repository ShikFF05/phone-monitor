package ru.phonemonitor.app;

import android.app.Activity;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Полноэкранное приложение-пульт. Показывает дашборд с ПК по USB. */
public class MainActivity extends Activity {
    static final String URL = "http://127.0.0.1:8765/";

    static final String OFFLINE =
        "<html><head><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
      + "<body style='margin:0;height:100vh;background:#0b0f14;color:#e8f0ff;font-family:sans-serif;"
      + "display:flex;align-items:center;justify-content:center;flex-direction:column;gap:14px'>"
      + "<div style='width:52px;height:52px;border-radius:50%;border:4px solid #1f2a3a;border-top-color:#4ade80;"
      + "animation:s 1s linear infinite'></div>"
      + "<div style='font-size:20px;font-weight:800'>Жду ПК...</div>"
      + "<div style='font-size:14px;color:#8b9bb4;text-align:center;padding:0 32px'>"
      + "Включи программу на компьютере и проверь USB-кабель</div>"
      + "<style>@keyframes s{to{transform:rotate(360deg)}}</style></body></html>";

    final Handler ui = new Handler(Looper.getMainLooper());
    WebView web;
    boolean online = false;
    long lastBack = 0;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
                | WindowManager.LayoutParams.FLAG_FULLSCREEN
                | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS);
        getWindow().setBackgroundDrawableResource(android.R.color.black);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
            getWindow().setAttributes(lp);
        }

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);   // всегда свежий интерфейс после обновления
        s.setLoadWithOverviewMode(false);
        s.setUseWideViewPort(true);
        web.setBackgroundColor(Color.BLACK);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView v, String url) {
                if (url != null && url.startsWith("http://127.0.0.1")) {
                    online = true;
                }
            }
            @Override
            public void onReceivedError(WebView v, int code, String desc, String failingUrl) {
                if (failingUrl != null && failingUrl.startsWith("http://127.0.0.1")) goOffline();
            }
        });
        setContentView(web);
        immersive();
        web.loadUrl(URL);
    }

    void immersive() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) {
                c.hide(WindowInsets.Type.systemBars());
                c.setSystemBarsBehavior(
                    WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_FULLSCREEN
              | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
              | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
              | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
              | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
              | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
        // system bar успевает показаться после первого layout — дожимаем
        getWindow().getDecorView().post(() -> {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                WindowInsetsController c = getWindow().getInsetsController();
                if (c != null) c.hide(WindowInsets.Type.systemBars());
            }
        });
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) immersive();
    }

    void goOffline() {
        if (!online) return;
        online = false;
        web.loadDataWithBaseURL(null, OFFLINE, "text/html", "utf-8", null);
        ui.postDelayed(() -> web.loadUrl(URL), 3000);
    }

    @Override
    protected void onResume() {
        super.onResume();
        immersive();
        if (!online) web.loadUrl(URL);
    }

    @Override
    public void onBackPressed() {
        long now = System.currentTimeMillis();
        if (now - lastBack < 2000) {
            super.onBackPressed();
        } else {
            lastBack = now;
            android.widget.Toast.makeText(this, "Ещё раз — выйти", android.widget.Toast.LENGTH_SHORT).show();
        }
    }
}
