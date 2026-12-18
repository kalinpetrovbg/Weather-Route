# Weather Route

Current source version: **v1.0.21** (Web and Android).

[![Tests](https://github.com/kalinpetrovbg/Weather-Route/actions/workflows/tests.yml/badge.svg)](https://github.com/kalinpetrovbg/Weather-Route/actions/workflows/tests.yml)
[**Open the live demo**](https://kalinpetrovbg.github.io/Weather-Route/) · [Rome → Munich demo](https://kalinpetrovbg.github.io/Weather-Route/?lang=en&origin=Rome&destination=Munich)

English is the interface language on web and Android. City suggestions still support Latin and Cyrillic queries.

On a fresh launch without an explicit trip or saved route, Weather Route displays the Rome → Munich example. After eight seconds it offers an optional location dialog, unless the user has already started editing the trip. Choosing Use my location requests device permission, fills the detected starting city and clears and focuses the destination field. The example map and forecast remain labelled Example route until a destination is selected. Choosing Not now or denying permission leaves the example unchanged. Saved routes and explicit trip links take precedence. The Route tab is active by default; switch to City for a local hourly forecast.

What will the weather be like **when you get there**? Pick a road trip, compare available routes, and see the forecast at your estimated arrival time along the way.

![Weather Route — current Route interface](docs/dashboard.png)

Screenshots are captured from the actual application by Playwright, using reproducible sample weather and route data (not a live forecast).

## Try a trip

1. Open [Sofia → Plovdiv → Stara Zagora → Burgas](https://kalinpetrovbg.github.io/Weather-Route/?lang=en&origin=Sofia&via1=Plovdiv&via2=Stara%20Zagora&destination=Burgas). Type at least three characters in any location field to see city suggestions; select with touch, mouse or arrow keys and Enter. Use the dropdown beside a city to disambiguate a location.
2. Optionally open **Settings** (gear beside Share) and select **Use my location** to fill the starting city (or the city forecast search field). Allow device location access, then confirm the route or forecast. No background tracking.
3. Select a departure in the next five days. Times are displayed in your device time zone; point details also show the local time at the forecast location when different.
4. Compare distance, driving time and peak precipitation probability when the routing service returns alternatives. Select a marker or forecast card for local conditions.
5. Check the impact of leaving one or two hours later. **Share** copies a link to the current plan. A past departure falls back to now. Weather and routing data refresh when the link opens.

| City forecast | Android interface (browser capture of bundled WebView assets) |
| --- | --- |
| ![City weather card and hourly forecast](docs/city.png) | <img src="docs/mobile.png" width="285" alt="Weather Route Android interface with Settings and an adjacent save checkmark"> |

## Android

[**Download Android APK / GitHub Releases**](https://github.com/kalinpetrovbg/Weather-Route/releases)

The app checks for newer stable releases on open/resume (at most once every six hours after a successful check) and has an **Updates** action (Check for updates) inside Settings. It offers an APK download; Android requires confirmation to install. It never silently installs updates.


The [Android project](android/) packages the English-language planner with local favorites and Android sharing. Use the checkmark beside **Show route** (or **Forecast**) to save the selected route (including stops and alternative) or city locally. **Settings → Favorites** reopens it with the current departure time and fresh forecast; it does not store a weather snapshot. Location permission is optional and requested only after the user chooses **Use my location** in the onboarding dialog or Settings. See the [privacy policy](https://kalinpetrovbg.github.io/Weather-Route/privacy.html).

To build a test APK, install JDK 21, Android SDK Platform 36 and Build Tools 35.0.0, set `ANDROID_HOME`, then run:

```sh
cd android
./gradlew :app:assembleDebug :app:lintDebug
```

On Windows use `gradlew.bat`. The output is `app/build/outputs/apk/debug/app-debug.apk`. For release signing, set `WR_STORE` to an external keystore with alias `upload` and provide `WR_PASS` through the environment. Without these values `:app:bundleRelease` produces an unsigned AAB. Never commit signing material.

### Publish Android releases

The [Android release workflow](.github/workflows/android-release.yml) runs on relevant changes to main or manually. It builds, lints and verifies the APK, then publishes it with SHA-256 checksum and release metadata. Increase both `versionName` and `versionCode` in `android/app/build.gradle` for each release.

**Signing setup (once):** use an existing release keystore with alias `upload`, or create one locally:

```sh
keytool -genkeypair -keystore weather-route-release.jks -alias upload -keyalg RSA -keysize 3072 -validity 10000
```

Use the same password for key and store. Keep the keystore and a secure backup outside the repository. Add repository Actions secrets `WR_KEYSTORE_BASE64` (base64 of keystore bytes) and `WR_PASS` (password) at https://github.com/kalinpetrovbg/Weather-Route/settings/secrets/actions. PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\weather-route-release.jks))) | Set-Clipboard`. Never commit signing material. Run Android APK releases from Actions on main.

Without signing secrets the workflow publishes a debug preview (separate package ID, temporary key). Preview installs separately and cannot be upgraded in-place to stable. Stable releases use the same private key, increasing versions, and verified signature continuity. No Google Play publication is performed.

Temperatures and feels-like values are whole Celsius degrees, rounded to the nearest integer with half-degree ties away from zero (e.g. 2.5 → 3, -2.5 → -3). Missing values remain unknown.

## Run locally

Python 3.11+ and internet access. No database or API keys are required.

```sh
git clone https://github.com/kalinpetrovbg/Weather-Route.git
cd Weather-Route
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run main.py
```

Open [localhost:8501](http://localhost:8501). Run `python -m unittest -v` for offline tests. GitHub Actions checks Python and JavaScript syntax and runs offline JavaScript functional tests plus mocked Playwright browser tests (desktop and mobile) before Pages deployment.

For browser testing (Node.js 24 and Python 3):
```sh
npm install
npm test
npx playwright install chromium
npm run test:e2e
```
See [reliability analysis and test matrix](docs/reliability.md). The browser tests simulate API responses; they do not measure live provider uptime or validate the native Android shell.

## How it works

| Component | Responsibility |
| --- | --- |
| `backend.py` | Geocoding, road geometry, cumulative travel time, hourly forecast matching |
| `main.py` | Streamlit, input validation, in-memory caching and route comparison |
| `dashboard.js` + `style.css` | Shared responsive map, hourly weather cards, English controls and share links |
| `index.html` + `demo.js` | Shared Web/Android trip planner and forecast/ETA matching |
| `providers.js` | Replaceable geocoding, routing and hourly-weather adapters |
| `server/providers/weatherapi.py` | Server-only WeatherAPI evaluation adapter (not active in either app) |
| `server/providers/tomtom.py` | Server-only TomTom Orbis routing adapter (offline tested; inactive) |

To run the static demo, install the Node dependencies with `npm install` (which packages MapLibre into `vendor/`), then serve the static frontend via `python -m http.server 8765`. For deployment, copy only `index.html`, `demo.js`, `providers.js`, `dashboard.js`, `style.css`, `privacy.html` and `vendor/` into the public directory. GitHub Actions performs this packaging for Pages and Android. Pull requests run checks only.

The Web and Android planner use identical provider contracts. The defaults remain Open-Meteo geocoding/weather and OSRM routing. Credentialed providers will be accessed through a future server-side gateway, never directly using API keys embedded in the application. See [provider contracts](docs/PROVIDER_CONTRACTS.md). The legacy Streamlit entry point still uses its existing Python services.

OSRM supplies per-segment durations. The app samples each leg about every 45 minutes, up to 10 points per leg, keeping each waypoint once. It matches arrival timestamps to the nearest forecast hour, then displays times in the device time zone, with local point time in the selected details when different. The highest precipitation probability is a maximum across samples, not the probability of rain anywhere on the trip. Map pins and route forecast cards instead show a weather hazard advisory based on WMO weather codes, hourly precipitation and snowfall, wind and gusts, visibility and unrounded temperature. High precipitation probability alone does not raise the advisory. Green means no significant hazard forecast, yellow caution, orange high risk, red severe risk, grey incomplete data. The selected point explains the reasons. Thresholds are application heuristics, not official warnings or guarantees of safe road conditions; check local warnings and road reports. Departure comparison still displays peak precipitation probability separately, in neutral text.

Routes exclude live traffic, rest stops and time spent at waypoints. Weather between samples may differ. Alternative routes depend on availability and their order may change. The city view shows a weather details card and up to 120 selectable hourly forecasts, without a temperature chart.

## Data and privacy

When you grant permission after choosing **Use my location**, your device coordinates go directly to BigDataCloud for city-level reverse geocoding; the resulting city is matched to an Open-Meteo city centre. Exact device coordinates are not stored in favorites or shared links. See [BigDataCloud's fair use policy](https://www.bigdatacloud.com/docs/article/fair-use-policy-for-free-client-side-reverse-geocoding-api). City names go to [Open-Meteo / GeoNames](https://open-meteo.com/en/docs/geocoding-api). Coordinates go to [OSRM](https://project-osrm.org/) and [Open-Meteo](https://open-meteo.com/en/docs). Vector map tiles are served by [OpenFreeMap](https://openfreemap.org/) (© OpenMapTiles); road and map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Weather data © Open-Meteo under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Shared URLs include the selected locations and trip settings. Use the public demo URL to share outside your computer. Streamlit caches locations for 24 hours, routes for one hour and weather for 15 minutes. Public endpoints may throttle requests or be unavailable. The public demo is not approved for commercial production: Open-Meteo free API access is restricted to non-commercial use, and the OSRM demo endpoint requires separate usage-policy review. A gateway alone does not grant commercial rights. Review [Open-Meteo terms](https://open-meteo.com/en/terms), [OSRM usage](https://github.com/Project-OSRM/osrm-backend/wiki/Api-usage-policy) and [OpenFreeMap terms](https://openfreemap.org/tos/) before scaling.


The static Web and Android builds bundle MapLibre GL JS through `npm install` (generated `vendor/` assets). Run this before a local Android build. If WebGL or the renderer is unavailable, the route remains available as a labelled schematic without a basemap. The legacy Streamlit entry point uses that schematic unless MapLibre assets are separately integrated.


For the lightweight, offline-tested local city search candidate and its import procedure, see [P05 GeoNames evaluation](docs/GEONAMES_EVALUATION.md). It is not yet activated in Web/Android.

The private [P06 FastAPI gateway pilot](docs/GATEWAY_PILOT.md) provides versioned endpoints for local city lookup, routing and hourly forecasts. The public Web and Android application still use the existing providers; production activation is gated by budget controls and real acceptance tests.

[P07 safeguards](docs/P07_SAFEGUARDS.md) add bounded in-memory weather caching, duplicate-request coalescing, rate limits and persistent aggregate provider budgets for the private pilot. No TomTom route cache or public activation.

[P08 client integration](docs/P08_CLIENT_ACCEPTANCE.md) adds the shared configurable HTTPS gateway adapters, staged public provider controls and private live probe. Existing Web and Android development providers remain active until EC2 and account acceptance; the gateway remains inactive in the v1.0.21 source.

## License

WeatherRoute's original code and assets are proprietary. See [LICENSE](LICENSE). Third-party software, data and services remain subject to their respective licenses and terms.
