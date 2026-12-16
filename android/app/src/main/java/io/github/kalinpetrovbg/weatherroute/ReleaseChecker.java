package io.github.kalinpetrovbg.weatherroute;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONObject;

final class ReleaseChecker {
    static String newest(String installed, boolean preview) throws Exception {
        URL url = new URL("https://api.github.com/repos/kalinpetrovbg/Weather-Route/releases?per_page=30");
        HttpsURLConnection con = (HttpsURLConnection) url.openConnection();
        con.setConnectTimeout(8000);
        con.setReadTimeout(10000);
        con.setInstanceFollowRedirects(false);
        con.setRequestProperty("Accept", "application/vnd.github+json");
        con.setRequestProperty("User-Agent", "WeatherRoute-Android");
        try {
            if (con.getResponseCode()!=200) throw new IOException("Release service unavailable");
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            try (InputStream in = con.getInputStream()) {
                byte[] buffer = new byte[8192];
                int n;
                while ((n=in.read(buffer))!=-1) {
                    if (output.size()+n>2000000) throw new IOException("Response too large");
                    output.write(buffer,0,n);
                }
            }
            JSONArray releases = new JSONArray(output.toString("UTF-8"));
            String best=null;
            for (int i=0;i<releases.length();i++) {
                JSONObject release=releases.getJSONObject(i);
                if (release.optBoolean("draft")||release.optBoolean("prerelease")) continue;
                String v=ReleaseVersion.fromTag(release.optString("tag_name"));
                if (v==null || (!preview&&ReleaseVersion.compare(v,installed)<=0)) continue;
                if (best!=null&&ReleaseVersion.compare(v,best)<=0) continue;
                JSONArray assets=release.optJSONArray("assets");
                if (assets==null) continue;
                for (int j=0;j<assets.length();j++) {
                    JSONObject asset=assets.getJSONObject(j);
                    if (asset.optLong("size")>0&&ReleaseVersion.apkUrl(v).equals(asset.optString("browser_download_url"))) {
                        best=v;break;
                    }
                }
            }
            return best;
        } finally {con.disconnect();}
    }
    private ReleaseChecker() {}
}
