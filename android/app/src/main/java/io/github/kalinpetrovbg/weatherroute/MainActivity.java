package io.github.kalinpetrovbg.weatherroute;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.webkit.*;
import android.widget.FrameLayout;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.Arrays;
import java.util.List;

public final class MainActivity extends Activity {
    private static final String LOCAL = "appassets.androidplatform.net";
    private static final String PUBLIC = "https://kalinpetrovbg.github.io/Weather-Route/";
    private static final List<String> ASSETS = Arrays.asList(
        "/index.html", "/demo.js", "/dashboard.js", "/style.css", "/privacy.html", "/mobile.js");
    private static final List<String> SERVICES = Arrays.asList(
        "api.open-meteo.com", "geocoding-api.open-meteo.com",
        "router.project-osrm.org", "tile.openstreetmap.org");
    private WebView web;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xff080e19);
        web = new WebView(this);
        web.setBackgroundColor(0xff080e19);
        root.addView(web);
        setContentView(root);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets edges = insets.getInsets(
                    android.view.WindowInsets.Type.systemBars() |
                    android.view.WindowInsets.Type.displayCutout() |
                    android.view.WindowInsets.Type.ime());
                view.setPadding(edges.left, edges.top, edges.right, edges.bottom);
            }
            return insets;
        });
        root.requestApplyInsets();
        WebSettings settings = web.getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setGeolocationEnabled(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString() + " WeatherRoute/1.0");
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                Uri uri = req.getUrl();
                String path = uri.getPath();
                if ("https".equals(uri.getScheme())) {
                    if (SERVICES.contains(uri.getHost()) && !req.isForMainFrame()) return null;
                    if (LOCAL.equals(uri.getHost()) && ASSETS.contains(path)) {
                        String type = path.endsWith(".js") ? "text/javascript" :
                            path.endsWith(".css") ? "text/css" : "text/html";
                        try {
                            return new WebResourceResponse(type, "UTF-8", getAssets().open(path.substring(1)));
                        } catch (IOException ignored) { /* Default to a local 404. */ }
                    }
                }
                return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                        null, new ByteArrayInputStream(new byte[0]));
            }

            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri uri = req.getUrl();
                if (!req.isForMainFrame() || !"https".equals(uri.getScheme())) return true;
                if (LOCAL.equals(uri.getHost()) && "/privacy.html".equals(uri.getPath())) {
                    WebView policy = new WebView(MainActivity.this);
                    policy.getSettings().setAllowFileAccess(false);
                    policy.getSettings().setAllowContentAccess(false);
                    policy.setWebViewClient(this);
                    policy.loadUrl(uri.toString());
                    android.app.AlertDialog dialog = new android.app.AlertDialog.Builder(MainActivity.this)
                        .setView(policy).setPositiveButton(android.R.string.ok, null).create();
                    dialog.setOnDismissListener(ignored -> policy.destroy());
                    dialog.show();
                } else if (LOCAL.equals(uri.getHost()) && "/share".equals(uri.getPath())) {
                    String link = Uri.parse(PUBLIC).buildUpon().encodedQuery(uri.getEncodedQuery()).build().toString();
                    Intent share = new Intent(Intent.ACTION_SEND).setType("text/plain")
                        .putExtra(Intent.EXTRA_TEXT, link);
                    startActivity(Intent.createChooser(share, "Weather Route"));
                } else if (Arrays.asList("open-meteo.com", "project-osrm.org",
                        "www.openstreetmap.org", "kalinpetrovbg.github.io", "docs.github.com",
                        "osmfoundation.org", "kalin-petrov.com", "github.com").contains(uri.getHost())) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    } catch (android.content.ActivityNotFoundException ignored) {
                        android.widget.Toast.makeText(MainActivity.this, uri.toString(),
                            android.widget.Toast.LENGTH_LONG).show();
                    }
                }
                return true;
            }
        });
        web.loadUrl("https://" + LOCAL + "/index.html");
    }

    @Override protected void onDestroy() {
        ((FrameLayout) web.getParent()).removeView(web);
        web.destroy();
        super.onDestroy();
    }
}
