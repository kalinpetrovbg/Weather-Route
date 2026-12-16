# WeatherRoute — Next Roadmap

Status: Planned. No infrastructure changes have been deployed as part of this document.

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

The priority is INFRA-01, followed by a small proof of concept. All tasks remain planned.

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

OpenFreeMap + MapLibre replaces direct public OSM raster requests in the static Web/Android candidate. MapLibre is packaged locally at build time; a labelled schematic preserves route interactions when WebGL is unavailable. Integration is on a review branch pending CI and live device testing. No API credentials, EC2 access or paid subscription needed for this step. Weather, routing (OSRM until TomTom tests pass), and geocoding are unchanged.
