package io.github.kalinpetrovbg.weatherroute;
final class ReleaseVersion {
    static boolean valid(String v) {
        return v != null && v.matches("(0|[1-9][0-9]{0,5})\\.(0|[1-9][0-9]{0,5})\\.(0|[1-9][0-9]{0,5})");
    }
    static String fromTag(String tag) {
        if (tag == null || !tag.startsWith("android-v")) return null;
        String v = tag.substring(9);
        return valid(v) ? v : null;
    }
    static int compare(String a, String b) {
        if (!valid(a) || !valid(b)) throw new IllegalArgumentException("Invalid version");
        String[] x = a.split("\\."), y = b.split("\\.");
        for (int i=0;i<3;i++) {
            int c = Integer.compare(Integer.parseInt(x[i]), Integer.parseInt(y[i]));
            if (c!=0) return c;
        }
        return 0;
    }
    static String apkUrl(String v) {
        if (!valid(v)) throw new IllegalArgumentException("Invalid version");
        return "https://github.com/kalinpetrovbg/Weather-Route/releases/download/android-v"+v+"/weather-route-v"+v+".apk";
    }
    private ReleaseVersion() {}
}
