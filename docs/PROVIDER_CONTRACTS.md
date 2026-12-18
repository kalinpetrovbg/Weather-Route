# Web and Android provider contracts

The modules in `providers.js` isolate the current vendor APIs from the static trip planner (`demo.js`). The factory `createProviders({geocoding, routing, weather})` accepts independently replaceable adapters. The default implementations require no keys and retain the current development behavior.

| Adapter | Method | Result |
| --- | --- | --- |
| Geocoding | `search(name, {count, language, countryCode, signal})` | Array of cities with name, latitude, longitude, IANA timezone; optional admin1, country, country_code |
| Routing | `alternatives(places)` | 1–3 routes with distance in metres, duration in seconds, path as [longitude, latitude] vertices, and points with position, name and cumulative elapsed seconds |
| Weather | `hourly(points)` | Map keyed by stringified [longitude, latitude], each report containing IANA timezone and hourly series |
 
Router adapters must retain the origin, destination and ordered waypoints, and provide genuine route-derived cumulative travel times. Return only alternatives actually provided by the routing service. No application-level distance limit is imposed. OSRM remains active pending long-distance TomTom Orbis tests.

Weather series use Unix seconds in strictly increasing order and equal-length arrays for all required fields. The units are Celsius, km/h for wind and gusts, millimetres for precipitation, metres for visibility and centimetres for snowfall; humidity and precipitation probability are percentages. Weather codes use WMO groups. Missing observations must remain null, not zero. No weather provider may claim equivalent coverage without verifying the forecast horizon and risk fields.

BigDataCloud reverse geocoding stays client-side under user location consent; do not send exact device coordinates through the future gateway or store them in its cache. Only the resulting city is searched by the forward geocoder. The legacy Streamlit component retains its existing Python services and inline autocomplete compatibility path.

## Future gateway

Keep any TomTom, WeatherAPI and GeoNames secrets in server environment variables. Web and Android should call the same HTTPS API with validated bounded requests; update the Android host allowlist, privacy policy and dynamic attribution before enabling a new provider. Do not fall back silently to a provider with incompatible commercial terms or materially different data. Tests should use fixtures without keys, and live acceptance tests must verify real alternatives for long routes, hourly coverage, correct ETAs and waypoint handling.

No gateway is deployed by this step. No paid services are activated.

## Server-side evaluation adapters

`server/providers/weatherapi.py` is an offline-tested Python candidate for the future gateway. Its `forecast(points, days=3)` returns a list of canonical reports in input order (including duplicates); the gateway can associate that list with the requested positions and the Web/Android adapter can build its Map. It does not import or alter the static frontend. See [WeatherAPI evaluation](WEATHERAPI_EVALUATION.md) for limitations, error codes, coverage checks and live-test gates.


`server/providers/tomtom.py` implements `alternatives(places, depart=None, max_alternatives=2, traffic="live")`, returning the same route objects as the P02 frontend (metres, seconds, [lon, lat] geometry, cumulative ETA checkpoints). Each checkpoint includes `etaInterpolated` and `pathIndex`; each route includes `etaMethod` and `maxProgressGapSeconds`. The latter reflects the largest gap between accepted provider/leg anchors. Preserve these metadata in the future gateway and distinguish estimates from direct provider progress. Temporal departure comparisons must re-route or clearly disclose when they reuse one route's durations. See [TomTom evaluation](TOMTOM_EVALUATION.md).
