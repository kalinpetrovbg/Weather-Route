# Reliability analysis

Scope: static browser planner (also used by Android), shared dashboard, and forecast data validation in Python. This is a failure-mode analysis, not a measured SLA or live availability benchmark.

| Failure mode | Behavior | Verification |
| --- | --- | --- |
| Network error / HTTP 502, 503, 504 | At most one retry per browser request; 10-second timeout per attempt | Node functional tests |
| HTTP 429 | No automatic retry; explicit rate-limit message and user retry | Node and browser tests |
| Invalid JSON, incomplete batch, invalid hourly series | Reject data rather than invent weather; explicit retry clears browser cache | Node and browser tests |
| Noncontiguous hourly timestamps | Binary search, nearest sample within 30 minutes; earlier sample on ties | Node tests |
| Missing weather values | Null remains unknown; not interpreted as zero probability | Node tests |
| Invalid or zero-duration route geometry | Reject incomplete route; no invalid ETA | Node tests |
| Very short or long route | Retain endpoints and bounded time sampling per leg | Node tests |
| Multiple legs, reversal, past departure | Retain waypoint once, cumulative driving time, reverse trip, reset expired departure | Node and browser tests |
| Timezone and daylight saving | Match timestamps in UTC and format in local timezone | Node tests |
| Unknown city, duplicate adjacent stops, no driving route | Show actionable error, keep input available | Browser tests |
| City autocomplete | Three-character minimum, 300 ms debounce, bounded request/cache, cancel obsolete lookups, manual entry remains available | Browser tests |
| Mobile viewport and bilingual UI | Check rendered results, controls, width and language | Browser tests |

## Reproduce

Run `npm test` and `npm run test:e2e` after installing Playwright Chromium. The E2E suite intercepts all external APIs and tile requests for deterministic testing, and runs on desktop and mobile viewport projects. CI publishes the HTML report and gates GitHub Pages deployment.

## Known limitations

- Public OSRM, Open-Meteo and OSM tile services have independent availability and usage limits. There is no guaranteed uptime, alternative provider or offline forecast store.
- Retry is bounded per request; a complete multi-provider plan may take longer. Rate limiting is deliberately not retried automatically.
- Routes exclude live traffic, rest stops, time spent at waypoints, and road closures not reflected in the provider. Weather between sampled points is unknown.
- The planner rejects a trip if a required forecast falls outside its available horizon. Future departure comparisons can return unknown rather than misleading zero.
- Browser viewport tests do not replace Android emulator/device instrumentation or Streamlit integration tests.
- Automated fixtures establish expected behavior under controlled conditions, not real-world forecast accuracy. Production availability, forecast error, and p95 latency require separate monitoring and representative data.
