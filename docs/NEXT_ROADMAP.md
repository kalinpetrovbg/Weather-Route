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
