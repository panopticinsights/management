package ua.logistics.cargo;

import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

import java.util.Locale;

/**
 * Обёртка мини-приложения «Логістика України»: карточки грузовых предложений.
 * Адрес сервера можно поменять в настройках (он меняется при переподъёме туннеля).
 */
public class MainActivity extends Activity {

    private static final String PREFS = "cargo";
    private static final String KEY_URL = "url";

    /** Адрес по умолчанию — публичный туннель к приложению на Mac. */
    private static final String DEFAULT_URL = "https://sodium-appears-households-bride.trycloudflare.com/mini";

    private WebView web;
    private EditText urlBox;
    private View settingsView;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);

        String url = getPreferences(MODE_PRIVATE).getString(KEY_URL, DEFAULT_URL);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#f4f6fa"));

        settingsView = buildSettings(url);
        settingsView.setVisibility(View.GONE);
        root.addView(settingsView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(true);
        s.setSupportZoom(true);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient());
        web.setBackgroundColor(Color.parseColor("#f4f6fa"));
        root.addView(web, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        setContentView(root);
        web.loadUrl(url);
    }

    /** Панель настроек: адрес сервера и кнопка «Открыть». */
    private View buildSettings(String url) {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setPadding(16, 20, 16, 16);

        urlBox = new EditText(this);
        urlBox.setText(url);
        urlBox.setSingleLine(true);
        urlBox.setTextSize(13);
        bar.addView(urlBox, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        android.widget.Button ok = new android.widget.Button(this);
        ok.setText("OK");
        ok.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String value = urlBox.getText().toString().trim();
                if (value.isEmpty()) {
                    return;
                }
                if (!value.startsWith("http")) {
                    value = "https://" + value;
                }
                getPreferences(MODE_PRIVATE).edit().putString(KEY_URL, value).apply();
                web.loadUrl(value);
                settingsView.setVisibility(View.GONE);
                Toast.makeText(MainActivity.this,
                        String.format(Locale.US, "Адрес сохранён: %s", value),
                        Toast.LENGTH_SHORT).show();
            }
        });
        bar.addView(ok);
        return bar;
    }

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(Menu.NONE, 1, Menu.NONE, "Адрес сервера");
        menu.add(Menu.NONE, 2, Menu.NONE, "Обновить");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == 1) {
            settingsView.setVisibility(settingsView.getVisibility() == View.VISIBLE
                    ? View.GONE : View.VISIBLE);
            return true;
        }
        if (item.getItemId() == 2) {
            web.reload();
            return true;
        }
        return super.onOptionsItemSelected(item);
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onRestoreInstanceState(Bundle saved) {
        super.onRestoreInstanceState(saved);
        web.restoreState(saved);
    }

    @Override
    protected void onPause() {
        web.onPause();
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }
}
