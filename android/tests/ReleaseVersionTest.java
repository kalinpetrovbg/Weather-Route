package io.github.kalinpetrovbg.weatherroute;
public final class ReleaseVersionTest {
    private static void check(boolean ok) {if(!ok)throw new AssertionError();}
    public static void main(String[] args) {
        check(ReleaseVersion.compare("1.10.0","1.9.9")>0);
        check(ReleaseVersion.compare("1.0.0","1.0.0")==0);
        check(ReleaseVersion.compare("1.0.0","2.0.0")<0);
        check("1.2.3".equals(ReleaseVersion.fromTag("android-v1.2.3")));
        check(ReleaseVersion.fromTag("android-preview-v1.2.3")==null);
        check(ReleaseVersion.fromTag("android-v1.2.3-beta")==null);
        check(!ReleaseVersion.valid("1.02.3"));
        check(!ReleaseVersion.valid("1.2.3/../../other"));
        check(ReleaseVersion.apkUrl("1.2.3").endsWith("/android-v1.2.3/weather-route-v1.2.3.apk"));
        System.out.println("9 release version checks passed");
    }
}
