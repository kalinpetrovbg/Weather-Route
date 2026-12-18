# P06 — WeatherRoute FastAPI Gateway

Private, single-worker pilot for the existing shared EC2. This is not a public
production API or a Web/Android cutover. No storage of users, routes, or travel
history. SQLite is the read-only local GeoNames reference database only.
P07 adds bounded forecast caching, local aggregate provider budgets and private-pilot rate limits. See [P07 safeguards](P07_SAFEGUARDS.md); public access protections and real acceptance remain outstanding.
Production client connection and live provider acceptance are P08/P09.

## Endpoints

All coordinates are [longitude, latitude]; route durations are seconds,
distances metres. All timestamps are Unix seconds. Every data/capabilities
endpoint uses the same server-side **private operator bearer token** during
the pilot. Health is liveness only and never calls providers.

| Method | Path | JSON request / result |
| --- | --- | --- |
| GET | /healthz | status, apiVersion |
| GET | /v1/capabilities | explicit selected providers, maxForecastDays, maxForecastPointsPerRequest |
| POST | /v1/geocode | name, count (1–100), language=en, optional countryCode → provider, results |
| POST | /v1/routes | places (2–4 name/pos objects), depart (optional Unix seconds), maxAlternatives (0–2), traffic → provider, routes |
| POST | /v1/forecast | points (1–10 coordinate pairs), days (1–7) → provider, days, reports [{pos, report}] |

Route objects include the P04 geometry, cumulative ETA and interpolation
metadata. Weather reports preserve order, timezone, nulls and hourly units.
Batch up to ten unique forecast points at a time; the client may group and
reassemble batches for a trip with several alternatives.

HTTP errors return `{"detail":{"code":"..."}}`; examples: input 422, route
404, unauthorized 401, rate/quota 429, plan 422, data 502, busy/disabled/
unavailable 503, body_too_large 413, content_type 415. Upstream auth errors
are sanitized as service failures, no keys or raw upstream payloads returned.

## Configuration (all providers disabled initially)

Use environment variables, not a committed .env or shell history. The private
operator token may be generated with Python's secrets.token_urlsafe(32).
Do not include it or any vendor API key in Web JS, Android assets, or URLs.

| Variable | Values / default |
| --- | --- |
| WR_GATEWAY_ACCESS_TOKEN | 32–128 URL-safe ASCII characters; required before enabling providers |
| WR_GEONAMES_DB | absolute path to the imported SQLite snapshot; empty disables |
| WR_ROUTING_PROVIDER | disabled (default), tomtom |
| TOMTOM_API_KEY | required when selecting tomtom |
| WR_WEATHER_PROVIDER | disabled (default), weatherapi, open-meteo-development |
| WEATHERAPI_KEY | required when selecting weatherapi |
| WR_ALLOW_NONCOMMERCIAL_DEV | 1 explicitly acknowledges private noncommercial Open-Meteo development mode |
| WR_ALLOWED_ORIGINS | optional comma-separated exact HTTPS origins; empty default |

WeatherAPI's candidate maximum is three forecast calendar days. Requests for
seven days against that provider fail instead of silently shortening the
current five-day experience. Open-Meteo's hosted free API is non-commercial:
the development adapter retains up to seven days, requires explicit opt-in,
and is not approved for commercial/public production by this step. See
https://open-meteo.com/en/terms and https://open-meteo.com/en/docs.
TomTom remains a paid-quota-sensitive candidate until actual account limits
and long alternate routes are verified. No automatic provider fallback,
retry loops, paid top-ups, or credentials included by this change.

## Local smoke test (no vendor calls)

Use a separate gateway virtual environment, avoiding the Streamlit dependencies
on EC2. The following commands run only a loopback test; no public Nginx
configuration or Security Group changes are part of P06.

```bash
python3 -m venv .venv-gateway
.venv-gateway/bin/python -m pip install -r requirements-gateway.txt
.venv-gateway/bin/python -m uvicorn server.gateway:app \
    --host 127.0.0.1 --port 8003 --workers 1 --no-access-log
```

From another local shell: `curl --fail http://127.0.0.1:8003/healthz`.
Re-check port and server memory/disk before starting any service.
The health check is not a provider readiness test.

For local tests: install requirements-gateway-test.txt alongside the
repository requirements and run `python -m unittest -v`.

## Safety boundaries and remaining deployment gates

- One synchronous provider operation and JSON response serialization at a time.
- 16 KiB decompressed JSON request cap, including chunked bodies; 8 MiB
  streamed upstream success-response cap, 64 KiB error cap. These are pilot
  memory limits, not a distance limit. Complex long routes may exceed the cap;
  fail explicitly instead of truncating geometry. Verify real long-route
  response sizes and temporary allocation peaks on EC2 before activation.
- No redirects on vendor requests; bounded connect/read timeouts, but best-effort deadlines and durable local budget accounting are now covered in [P07 safeguards](P07_SAFEGUARDS.md). Strict end-to-end hard termination is not guaranteed. No access logs for local pilot, no public API docs, no wildcard
  CORS. CORS is not authentication.
- Never send precise device location through the gateway: the existing
  client-side consent/reverse-geocoding flow resolves a city first. The API
  accepts selected city centres and sampled route coordinates, not raw
  device telemetry. This is a client integration constraint, not a geographic
  verification feature.
- Public Web/Android must never contain the private pilot token. Verify P07 limits against vendor accounts and implement public API protections before switching the app to the gateway. Public production endpoint remains off.
- One worker on loopback, with external network traffic measured during
  acceptance. HTTPS reverse proxy and stable domain are a later deployment
  step; do not use the development server exposed on 0.0.0.0.

For live provider configuration, initialize the P07 quota ledger and set explicit provider limits first. Running the all-disabled local smoke does not require the ledger.

P08: Optional gated public geocoding/routing access via `WR_PUBLIC_PROVIDERS` and `WR_PUBLIC_READY=1` is implemented but disabled by default; no public forecast access. See [P08 client acceptance](P08_CLIENT_ACCEPTANCE.md) for rate/HTTPS/proxy and readiness requirements. Operator-only probe uses the token outside the clients.
