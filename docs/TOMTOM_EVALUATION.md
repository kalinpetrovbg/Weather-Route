# P04 — TomTom Orbis Routing API v3 evaluation

**Status:** server-side adapter implemented and tested with synthetic response fixtures, not a live vendor integration. The published Web/Android builds still route via OSRM.

## Free allowance and real alternatives

As of 18 Dec 2026 [TomTom pricing](https://docs.tomtom.com/pricing) lists 20,000 free monthly Routing API requests for Orbis. Confirm the account's free entitlement and billing rules with its dashboard, no payment method/top-ups enabled without approval. The Orbis [Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/calculate-route) endpoint accepts `maxPathAlternativeRoutes` 0–5; the pilot requests two additional routes per call for up to three total (the existing UI capacity). A response may contain fewer, especially on long journeys or where real alternatives do not exist. We do not cap journey distance at 100 km. Use `fast` for long-distance planning; the provider may still time out under its own compute limit. Do not retry automatically or invent alternative routes. Response size is bounded to one million vertices per route, independent of distance.

## Correct progress and waypoint handling

- POST the documented origin/destination Point and optional ordered MultiPoint waypoints, in [longitude, latitude] order.
- Request route and leg summaries, per-leg LineStrings and route-level progress points. The v3 fields are `travelDurationInSeconds`, `lengthInMeters`, `pathIndex` and `distanceInMeters`, not the Genesis/v2 travel-time fields.
- Join the leg paths using the final provider progress index to determine whether shared junction vertices are counted once or duplicated. Reject malformed/jumping geometry, inconsistent totals, invalid coordinate order, missing or nonmonotonic progress, or endpoints more than 5 km from the requested city centres (same road-snap tolerance as OSRM, not a route distance restriction).
- Keep cumulative vendor time/distance anchors, using confirmed leg summaries at waypoint boundaries. For a vertex between anchors, apply the documented interpolation based on cumulative Haversine distance along actual geometry. Mark interpolated times as estimates via `etaInterpolated`; never claim these are directly returned provider times. `maxProgressGapSeconds` makes sparse progress inspectable.
- Sample approximately every 45 minutes, capped at nine intervals per leg, retaining all waypoints once. Only distinct returned paths count as alternatives. Publish neither invented geometry nor a single route represented as multiple.
- Traffic mode defaults to live (including historical data); historic-only comparison is supported. UTC departure date/time can be supplied. The future gateway/clients must propagate selected departure time and distinguish shifted-weather comparisons that reuse travel durations from newly calculated routes.

## Credentials and one-request acceptance probe

Configure `TOMTOM_API_KEY` in server environment or secret storage. No API key appears in the browser or Android package. The adapter sends the key in the `TomTom-Api-Key` header to a fixed HTTPS endpoint, disables redirects and retries, bounds timeouts, and exposes sanitized errors. Redact headers and request bodies from production logs. No new dependency besides existing requests.

Offline suite: `python -m unittest -v test_tomtom_provider`.

**Only after configuring an authorized free account key**, run a real acceptance probe. The explicit `--live` consumes one API request; no live call is made otherwise:

```bash
python -m server.providers.tomtom_probe --live --case rome-munich
```

Available cases: `sofia-burgas`, `sofia-berlin`, `london-istanbul`, `new-york-los-angeles`, `rome-innsbruck-munich`. Run individual cases, inspect the number of returned routes, travel times, geometry, sample counts and progress gaps. A single real route is valid; alternatives on long-distance cases remain an acceptance requirement. Do not imply that mocked 5,500 km tests establish live service availability.

## Release gates

- Validate actual free-account responses and account-specific commercial/attribution, pricing and cache retention terms. [Orbis introduction](https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/product-information/introduction) describes displaying route geometry on other map providers' tiles; verify the applicable license before activation.
- Ensure weather coverage at every route ETA, including long journeys and explicit UTC departures. Verify multi-waypoint geometry and actual response boundary index convention.
- Finish P06 gateway, P07 rate limits/cost and caching safeguards, P08 integration tests, and P09 deployment. Update the actual provider display, privacy notice and Android HTTPS allowlist for the gateway hostname; never ship TomTom credentials.
- No silent commercial-provider fallback or subscription/top-ups. OSRM remains active until the user approves production configuration.

References: [v3 migration guide](https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/product-information/migration-guide), [FAQ](https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/product-information/faq), [pricing](https://docs.tomtom.com/pricing).
