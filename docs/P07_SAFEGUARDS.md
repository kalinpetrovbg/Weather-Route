# P07 — Cost and resource safeguards

Private pilot only. No Redis, additional AWS resources, user accounts or
route-history database. GeoNames remains a read-only SQLite reference catalog.
Only aggregate provider quota counters persist as a small JSON file. Forecast
cache is bounded process memory; no persistent forecast or route history.

## Cache and coalescing

- A maximum 8 MiB of serialized weather reports and 512 entries (plus Python
  object/key overhead), LRU eviction and at most ten minutes freshness.
  Entries are reused only for exact same sampled coordinate, provider and
  requested forecast days. No rounding of coordinates; nulls and timezones
  preserved. Expired entries are inaccessible, evicted opportunistically.
- Partial overlap between forecast batches uses cached positions and requests
  only the misses. Cache is populated after successful normalization, never
  on upstream errors or partial failures. Identical concurrent forecast
  point sets/days share the leader; followers wait at most two seconds for
  cache-eligible results, otherwise receive busy (503). Distinct concurrent
  work remains fail-fast; one worker only.
- Respect upstream Cache-Control no-cache/no-store/private, Pragma no-cache,
  Vary *, Set-Cookie and max-age/s-maxage/Age. An Expires-only response is
  conservatively not cached. When no freshness directive is present, the
  provider must permit data copies and the pilot uses a ten-minute cap.
  WeatherAPI terms allow copies with required free-plan credit; review
  whether one subscription covers the Web and Android variants as one
  service before release. Open-Meteo development remains noncommercial.
- **No TomTom route caching or reuse.** The documented Orbis v3 response
  headers contain no-cache/no-transform. Do not retain route geometry or
  apply a fixed TTL in lieu of revalidation. Route budget still checked.
  References: https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v3/calculate-route ,
  https://www.weatherapi.com/terms , https://open-meteo.com/en/terms .

## Durable budgets (fail closed)

An operator must initialize a private absolute-path ledger once, before
enabling any live external provider. Missing or corrupt ledger, missing
limits and backward UTC date changes fail closed. Writes use an exclusive
Linux file lock, fsync, atomic replace and directory fsync. Keep the
directory owner-only, do not delete the ledger or lock, and retain aggregate
counts through deployments and migration. No keys, names, coordinates,
client IPs or individual request logs are stored in the ledger.

```bash
mkdir -p "$HOME/weatherroute-data"
chmod 700 "$HOME/weatherroute-data"
# Run in the repo with the gateway virtual environment:
python -m server.safeguards init --path "$HOME/weatherroute-data/quota.json"
```

This initialization refuses existing state. Inspect the aggregate ledger
locally; it must not be served by Nginx or placed in a public repo.

| Environment setting | Meaning |
| --- | --- |
| WR_QUOTA_LEDGER | absolute initialized ledger path |
| WR_TOMTOM_DAILY_LIMIT / WR_TOMTOM_MONTHLY_LIMIT | explicit routing attempt budget |
| WR_WEATHERAPI_DAILY_LIMIT / WR_WEATHERAPI_MONTHLY_LIMIT | explicit weather attempt budget |
| WR_OPEN_METEO_DAILY_LIMIT / WR_OPEN_METEO_MONTHLY_LIMIT | explicit private noncommercial development budget |

Every configured live provider requires positive integer limits, with daily
<= monthly. There is deliberately **no default external allowance**.
Choose limits after reviewing the actual account's current entitlement;
leave headroom for other clients or manual use. No paid top-ups enabled.

Reserve before sending each external request; failures/timeouts consume the
reservation conservatively. Never refund a potentially sent request. A
WeatherAPI request for each unique uncached point costs one reserved unit;
Open-Meteo development batches reserve one unit per unique location (the
configured ten variables and <=7 days); TomTom reserves one unit per
Calculate Route request. Accounting follows these local assumptions, not a
vendor billing guarantee. Verify quota units, alternative routing accounting,
billing-period reset timezone and account caps during live acceptance.
If a multi-point weather request runs out of budget mid-batch, it fails
explicitly; already consumed units remain charged and no incomplete result
is cached. UTC day/month rollover is automatic, persisted through restart.

These are app-side ceilings, **not account-wide hard spending caps**:
other applications, shared keys, vendor-specific charges, account settings
and AWS resource costs are not controlled. Confirm vendor dashboard limits
and disable paid top-ups. Reference: https://open-meteo.com/en/pricing .

## Rate limits and deadlines

Private pilot global rolling 60-second windows (not per-user identities):
120 authenticated data/capabilities requests total, 90 geocode, 10 route,
30 forecast, 30 capabilities; both the global and endpoint limit apply.
Quota denial or rate denial returns HTTP 429; the latter includes Retry-After.
Cache hits count against the gateway rate limit, not vendor quota. No
client-IP trust, no anonymous public traffic yet.

Connect/read timeouts are clamped to a monotonic 45-second per-route and
60-second forecast-batch deadline. Streaming chunks and each following
upstream attempt check the remaining time. This is a best-effort deadline:
blocking DNS/socket reads and normalization can overrun it, so it is not a
hard worker termination guarantee. The one-operation gate remains held until
the blocking request/serialization finishes. Require Nginx request/connection
limits and resource tests before public exposure.

## Validation

Offline fixture suite checks durable counters, separate quotas, daily/monthly
UTC rollover, concurrent reservation safety, missing/corrupt state,
non-resettable init, cache byte/item ceilings, expiry/freshness directives,
overlapping points, concurrent duplicate requests, no-cache route behavior,
failed attempts, rate limiting, location-weighted accounting and deadline.
Twenty identical cached fixture forecasts use one simulated upstream call
(19 avoided); no real vendor requests or EC2 benchmarks are implied.

Next P08: real provider acceptance plus a shared frontend adapter, ensure no
pilot token or vendor secrets enter Web/Android, confirm weather horizon,
TomTom long alternatives, account-specific quotas, real traffic/cache
behavior and global publication access controls. P09: EC2 private deployment,
HTTPS and public activation only after readiness gates.

P08 additionally implements bounded per-peer ephemeral anonymous rate buckets for explicitly approved public geocoding/routing; this mode stays disabled by default. See [P08 client acceptance](P08_CLIENT_ACCEPTANCE.md).
