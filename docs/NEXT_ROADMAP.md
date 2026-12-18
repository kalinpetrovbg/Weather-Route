# WeatherRoute — Next Roadmap

Status: EC2 inventory completed; provider candidates under development. No infrastructure changes have been deployed.

## Goal

Start with existing AWS EC2 infrastructure, evaluate self-hosted Open-Meteo and reduce recurring API costs. Keep deployment portable for migration to a dedicated home mini-server when available, using a stable API domain. Launch free; introduce optional Pro Annual at EUR 2.99 after 10,000 Google Play downloads, subject to sustainable costs. See [Pro roadmap](PRO_ROADMAP.md).

## Infrastructure roadmap

| ID | Task | Status |
| --- | --- | --- |
| INFRA-01 | Audit available EC2 CPU, architecture/AVX2 compatibility, RAM, storage, network and current AWS costs. | Planned |
| INFRA-02 | Pilot self-hosted Open-Meteo using Docker and verify commercial licensing, attribution, data availability and model update strategy. | Planned |
| INFRA-03 | Benchmark memory, disk, CPU, download traffic, cold/warm latency and forecast coverage against current functionality. Compare total cost against hosted providers. | Planned |
| INFRA-04 | Develop FastAPI gateway with stable API domain and portable Docker Compose configuration. | Planned |
| INFRA-05 | Add shared cache (Redis/Valkey if justified), request coalescing, rate limits, timeouts, monitoring and budget safeguards. | Planned |
| INFRA-06 | Connect Web and Android to gateway; preserve forecast quality, timezone handling, risk indicators and graceful missing-data behavior. | Planned |
| INFRA-07 | Run load, functional, reliability and operating-cost tests. | Planned |
| INFRA-08 | Migrate to home mini-server after purchase, with backups, UPS, secure access, monitoring and rollback plan. | Planned |
| INFRA-09 | Audit routing, geocoding, map tiles and reverse geocoding terms; evaluate self-hosted OSRM, GeoNames-based geocoding and static/vector map alternatives. Benchmark global coverage and resource needs before choosing. | Planned |

## External services and cost controls

- Open-Meteo forecast: evaluate self-hosting; no vendor subscription does not mean zero AWS compute/storage/traffic costs. Follow AGPL and data licensing/attribution obligations.
- Open-Meteo geocoding: separate service; evaluate self-hosting or licensed alternative.
- OSRM: public demo is unsuitable as a dependable commercial routing backend. Benchmark regional/global self-hosting and compare alternatives before release.
- OpenStreetMap tiles: obey tile usage policy, attribution, identification and caching. Public tile access has no SLA and can be restricted. Evaluate suitable providers or hosted vector tiles.
- BigDataCloud: retain client-side reverse geocoding only under applicable fair-use terms; do not proxy free client-only requests.
- Cloudflare: evaluate free DNS/HTTPS/Tunnel within applicable limits.
- GitHub Actions: retain automated deployments and monitor applicable quotas.
- Google Play: account registration completed per owner; Play signing/AAB, testing and store compliance remain separate release tasks. Billing fees apply when Pro launches.
- AWS: review EC2, EBS, snapshots, public IPv4 and network egress costs before provisioning. Set budget alerts; alerts are not hard spending caps.

## Acceptance criteria

- No unapproved paid subscriptions or new AWS resources.
- Measured incremental operating costs and reliable commercial usage rights before public launch.
- No regression in key forecast, route, risk or city features without explicit approval.
- Stable API domain and reproducible deployment with documented migration/rollback.
- No commitment to global self-hosting until resource and coverage tests pass.

INFRA-01 inventory: Amazon Linux 2023 x86_64, 2 vCPU/AVX2, 913 MiB RAM (299 MiB available), 8 GiB root volume (2.1 GiB free), 1 GiB swap, existing Nginx/PostgreSQL/LearniKal/MovieML and existing app listeners. Full self-hosted Open-Meteo and global OSRM deferred; avoid Docker/Redis on this shared instance initially. Use lightweight FastAPI, SQLite, one worker and loopback port 8003 subject to re-check. AWS billing/cost inspection remains outstanding. No servers or subscriptions provisioned.

## Hosted routing candidate — TomTom Orbis

TomTom Orbis Routing API is the preferred hosted routing candidate for evaluation. OpenRouteService is not the preferred option because its hosted alternative-routing distance limit is incompatible with long-distance journeys. Keep OSRM as the existing development adapter and evaluate self-hosted OSRM for long-term infrastructure.

- Official pricing currently lists 20,000 free routing requests per month. Verify account-specific entitlements and commercial terms before launch; do not enable paid top-ups without approval.
- Use Orbis Routing API with alternative routes and cumulative travel progress for weather ETA sampling; preserve waypoint handling and route geometry.
- Test Rome–Munich, Sofia–Burgas, Sofia–Berlin, London–Istanbul and New York–Los Angeles; verify that long-distance alternatives are supported where genuinely available, and handle a single returned route honestly.
- Verify attribution, data retention/caching terms and compatibility with OpenFreeMap before production. TomTom's Orbis routing introduction permits displaying geometry on other suppliers' map tiles.
- Keep API credentials in the future backend environment, never in the public repository, browser or Android package.
- Status: candidate selected for PoC; no live API tests, production switch or paid subscription yet.

References: https://docs.tomtom.com/pricing ; https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/product-information/introduction ; https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/calculate-route

## P01 — map migration pilot

OpenFreeMap + MapLibre replaces direct public OSM raster requests in the static Web/Android candidate. MapLibre is packaged locally at build time; a labelled schematic preserves route interactions when WebGL is unavailable. Integration is on a review branch. The P01 commit passed GitHub Actions Python, Node and mocked browser tests; live tile and native Android testing remain outstanding. No API credentials, EC2 access or paid subscription needed for this step. Weather, routing (OSRM until TomTom tests pass), and geocoding are unchanged.


## P02 — shared Web/Android provider boundary

Status: merged into main with P01/P03; automated tests, Pages deployment and Android build passed (runs 50272802182 and 50272802138). Native device testing remains outstanding. See [provider contracts](PROVIDER_CONTRACTS.md).

- Separate geocoding, route alternatives with geometry and cumulative ETA, and hourly forecast adapters from the trip planner.
- Route, City, autocomplete and location city matching use the same geocoding contract in Web/Android. BigDataCloud remains a direct client-side reverse-geocoder.
- Preserve the existing development endpoints and forecast horizon until replacement providers pass their acceptance criteria. No new external service is activated.
- Add packaged module to Pages and Android; test independently replaceable providers, long route alternatives, forecast validation/batching, and existing browser flows.

Next: GeoNames-based geocoding (P05), FastAPI gateway (P06), caching/rate limits (P07), acceptance tests (P08), AWS deployment (P09). Live credentials, current commercial usage terms, and cloud capacity are separate release gates.

## P03 — WeatherAPI evaluation adapter

Status: server-only evaluation adapter merged into main. Combined CI passed (50268665185, 50272802182). The live-account test and activation gates remain outstanding.

- [WeatherAPI integration notes](WEATHERAPI_EVALUATION.md) — a normalized hourly report with weather, timestamp and timezone, missing data and risk-field handling, bounded requests and sanitized errors.
- Free account limit (verified 18 Dec 2026): 100,000 calls per month and three forecast calendar days; not equivalent to the current five-day experience. Each unique weather point spends one call in this pilot. Do not enable this provider in production or pay for a plan without approval.
- A server environment variable supplies the key when a real evaluation is requested; no key is needed for offline tests. No AWS resources or paid services provisioned.
- Keep the existing provider active. Before switching, test the free-plan response after any trial, coverage and field availability, build the shared gateway and quota safeguards, and require explicit approval for any loss of forecast coverage.


## P04 — TomTom Orbis routing evaluation adapter

Status: server-only candidate implemented and offline tested; live routing and activation remain outstanding. See [TomTom evaluation](TOMTOM_EVALUATION.md).

- Orbis **v3** POST schema, two additional alternative routes requested in a single call, optional UTC departure timestamp, historical/live traffic modes.
- Use real per-leg geometry and route progress anchors to calculate cumulative distance and elapsed time. Include each waypoint once; mark any between-anchor interpolated ETAs. No application-level 100 km distance restriction.
- Offline fixtures cover >900 km alternatives, a 5,500 km trip, large geometry, missing progress, waypoint order, duplicate geometry, credentials and error handling. These are not live routing results.
- No new credentials, cloud resources, paid plan or top-up. OSRM remains active pending gateway, verified long-distance alternatives, provider terms and production budget/rate limits.
- Explicit live probe can request one predefined journey at a time, consuming quota only when launched with the opt-in flag and a configured key.

## P05 — GeoNames local geocoder

Status: offline candidate implemented and tested; real extract import and gateway activation pending. See [GeoNames evaluation](GEONAMES_EVALUATION.md).

- Local SQLite city and indexed alias tables built from GeoNames cities500, countryInfo and admin1CodesASCII extracts; no API account or calls. CC BY 4.0 attribution required.
- Streaming, bounded disk build with atomic replacement, read-only search, Unicode aliases, country filter and preserved IANA timezones. Smaller settlements may be absent from this extract.
- 14 new fixture tests and synthetic 185,000-city/740,000-alias performance pilot. No production deployment or real dataset benchmark yet.
- Next P06: shared gateway with validation and explicit provider selection; P07: cache, concurrency and quota controls before public access.

## P06 — Stateless FastAPI gateway pilot

Status: implemented and offline-tested; local Uvicorn health smoke passed. See [gateway pilot](GATEWAY_PILOT.md). No EC2 installation, external credentials, public routing or client cutover yet.

- Separate lightweight gateway dependencies, one worker on loopback, private operator token; no user or route storage, provider selection explicit and disabled by default.
- Versioned capabilities, local GeoNames, TomTom alternatives with ETA metadata, weather reports with batching. WeatherAPI three-day maximum is explicit, never a silent downgrade. Open-Meteo development adapter preserves seven days only for explicitly opted-in noncommercial testing.
- Validated bounded inputs, one concurrent operation, bounded vendor response bytes, sanitized errors and no automatic fallback. 23 new offline API tests; 81 Python plus 23 JS unit tests passed.
- P07: shared cache, request coalescing, rate limits, wall-clock deadlines, provider quotas and budget safeguards; P08: real provider acceptance plus shared client adapter; P09: EC2 deployment and stable HTTPS domain.

## P07 — Cache and provider cost controls

Status: implemented and offline tested; see [P07 safeguards](P07_SAFEGUARDS.md). No EC2 installation or live provider account activation.

- RAM-only weather cache (8 MiB serialized bytes/512 entries/10-minute ceiling) with exact coordinate/day keys, overlapping batch reuse, upstream cache header checks and identical in-flight forecast coalescing. TomTom route responses are not cached or retained due to documented no-cache/no-transform directives.
- Persistent aggregate UTC daily/monthly quota ledger (JSON, file lock and atomic durable writes), explicit provider budgets required, pre-request reservation including failed attempts. No user/route history or additional database service. App-side limits are not vendor account-wide spending caps.
- Global/endpoint rolling rate limits; bounded request/streaming response sizes, one provider operation, best-effort monotonic upstream deadlines. Public abuse protections and real production capacity/account verification remain outstanding.
- 17 new offline tests; 98 Python and 23 JS unit tests passed locally. Twenty identical eligible fixture forecasts use one simulated upstream call. P08 real acceptance and shared client connection next; P09 private EC2 deployment and gated public activation.

## P08 — Shared client / staged acceptance

Status: client and API integration implemented, simulated tests added; actual provider credentials, real routing/forecast validation, EC2 and native device acceptance still pending. See [P08 client acceptance](P08_CLIENT_ACCEPTANCE.md).

- Shared Web/Android gateway adapters with explicit source rollout switches default off, exact HTTPS host allowlist, capabilities checks, no secrets, retries or implicit fallback. Forecast still requires seven days; selected departure passed to TomTom when enabled.
- Optional explicitly gated anonymous geocoding/routing only with bounded ephemeral per-peer rate limits and P07 aggregate budgets; no public weather mode because available candidates are not commercially equivalent. Pilot operator token remains private; proxy controls required before public rollout.
- Requested UI wording: Highest chance of rain/snow along route; dynamic provider credit and Android version 1.0.19 (versionCode 20). Public services unchanged until P09.
- Private opt-in live probe through the guarded gateway for long route cases and optional endpoint forecasts, never executed without credentials/EC2. P09 private deployment and measured acceptance next.
