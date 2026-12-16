package io.github.kalinpetrovbg.weatherroute;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.SystemClock;
import android.widget.Toast;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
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
    private final ExecutorService updates=Executors.newSingleThreadExecutor();
    private boolean foreground,checking,checked;
    private long checkedAt;
    private String offered;
    private AlertDialog updateDialog;
    private String installedVersion() {
        try {return getPackageManager().getPackageInfo(getPackageName(),0).versionName;}
        catch (android.content.pm.PackageManager.NameNotFoundException e) {return "";}
    }
    private void toast(String text) {Toast.makeText(this,text,Toast.LENGTH_LONG).show();}
    private void checkUpdate(boolean manual,boolean bg) {
        if (checking) {
            if(manual) toast(bg?"Вече проверяваме.":"Checking for updates…");
            return;
        }
        if(!manual&&checked&&SystemClock.elapsedRealtime()-checkedAt<21600000L) return;
        String version=installedVersion();
        if(!ReleaseVersion.valid(version)) return;
        boolean preview=getPackageName().endsWith(".debug");
        checking=true;
        if(manual) toast(bg?"Проверка за нова версия…":"Checking for updates…");
        updates.execute(()->{
            String found=null;boolean ok=false;
            try {found=ReleaseChecker.newest(version,preview);ok=true;}
            catch(Exception ignored) {}
            final String next=found;final boolean success=ok;
            runOnUiThread(()->{
                checking=false;
                if(isFinishing()||isDestroyed()||!foreground)return;
                checked=success;checkedAt=SystemClock.elapsedRealtime();
                if(!success) {
                    if(manual)toast(bg?"Неуспешна проверка. Опитай отново.":"Unable to check for updates. Try again.");
                } else if(next==null) {
                    if(manual)toast(bg?"Няма нова стабилна версия. Текуща: "+version:"No new stable release. Installed: "+version);
                } else if(manual||!next.equals(offered)) {
                    if(manual)showUpdate(next,version,preview,bg);
                    else web.evaluateJavascript("localStorage.getItem('weather-route.lang')", language->{
                        if(foreground&&!isDestroyed()&&!isFinishing())showUpdate(next,version,preview,"\"bg\"".equals(language));
                    });
                }
            });
        });
    }
    private void showUpdate(String next,String current,boolean preview,boolean bg) {
        if(updateDialog!=null&&updateDialog.isShowing())return;
        offered=next;
        String msg=preview
            ?(bg?"Налична е стабилна версия "+next+". Инсталира се отделно от тестовата.":"Stable version "+next+" is available. It installs separately from this preview.")
            :(bg?"Текуща версия: "+current+"\nНова версия: "+next+"\nИзтегли APK и потвърди обновяването в Android.":"Installed: "+current+"\nNew version: "+next+"\nDownload the APK and confirm the update in Android.");
        updateDialog=new AlertDialog.Builder(this)
            .setTitle(bg?"Нова версия на Weather Route":"Weather Route update available")
            .setMessage(msg).setNegativeButton(bg?"По-късно":"Later",null)
            .setPositiveButton(bg?"Изтегли APK":"Download APK",(d,which)->{
                try {startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(ReleaseVersion.apkUrl(next))));}
                catch(android.content.ActivityNotFoundException e){toast(bg?"Няма браузър за изтегляне.":"No browser available.");}
            }).create();
        updateDialog.show();
    }
    @Override protected void onResume() {
        super.onResume();foreground=true;checkUpdate(false,false);
    }
    @Override protected void onPause() {
        foreground=false;super.onPause();
    }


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
        settings.setUserAgentString(settings.getUserAgentString() + " WeatherRoute/" + installedVersion());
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
                } else if (LOCAL.equals(uri.getHost()) && "/check-update".equals(uri.getPath())) {
                    checkUpdate(true, "bg".equals(uri.getQueryParameter("lang")));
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
        foreground=false;
        updates.shutdownNow();
        if(updateDialog!=null)updateDialog.dismiss();
        if(web!=null){((FrameLayout) web.getParent()).removeView(web);web.destroy();}
        super.onDestroy();
    }
}
