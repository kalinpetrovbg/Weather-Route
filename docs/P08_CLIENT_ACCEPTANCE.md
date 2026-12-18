# P08 — Shared gateway client and staged acceptance

Web and Android use the same `providers.js` and `demo.js` assets. The
`GATEWAY_ROLLOUT` source configuration defaults to all false. This release
continues using existing direct development providers; no undeployed domain
is contacted. After EC2, account and public exposure acceptance, enable only
verified provider switches and rebuild both clients. Origin is fixed to
`https://api.weatherroute.kalin-petrov.com` and Android allowlists that HTTPS
host for subresource requests. No bearer/vendor credential, cookies, retry
or hidden fallback in the public client. Gateway capabilities must match
the selected provider; request bodies use validated normalized contract.
Seven forecast days remain required (current five-day travel experience).
WeatherAPI's three-day limit is not silently accepted.

The P08 private gateway remains the default. Operator-only live tests use the
server-side private token through loopback or the exact HTTPS host. A
deliberate optional partial public mode permits only verified geocoding
and/or routing, never the incomplete commercial weather candidates.
`WR_PUBLIC_PROVIDERS=geocoding,routing` requires `WR_PUBLIC_READY=1`, configured
providers, exact allowed HTTPS origins and the operator token; do not enable
these before P09 acceptance. Anonymous capabilities reveal only enabled
public providers. Invalid credentials do not enter anonymous mode.
Public requests have bounded ephemeral per-peer hash buckets (4 routing,
30 geocode, 10 capabilities/minute per client; global P07 limits also apply).
For production Nginx must overwrite forwarded IP headers, trust only the
loopback proxy, limit request rates/connections and suppress sensitive logs.
CORS is not authentication; public endpoints can be called outside browsers.
Budgets protect only this gateway; verify account limits and scope.
No user registration, persistent IP logs or route history.

## Acceptance checklist

- Run tests: UI (desktop and Android-origin narrow viewport), shared adapter
  route geometry and sampled ETA, real route options, forecast order and
  batches, no secret headers, failures without fallback, no forecast downgrade,
  restricted anonymous endpoints, quota/rate controls.
- Use the exact requested UI wording: **Highest chance of rain/snow along route**.
  This is the maximum sampled-point rain/snow precipitation probability, not
  the probability of at least one event anywhere on the entire trip.
- On actual EC2, import GeoNames, initialize the P07 ledger and set account
  budgets; run the private gateway on loopback. Keep keys out of Git and chat.
- With `WR_GATEWAY_ACCESS_TOKEN` set in the operator shell securely, run one
  real quota-spending probe at a time:
  `python -m server.gateway_probe --live --case rome-munich`.
  Further cases: sofia-burgas, sofia-berlin, london-istanbul, nyc-la.
  Check route alignment, >100 km alternatives when genuinely returned,
  max progress gaps, response sizes, RAM, wall-clock latency and quotas.
  A single valid route is not proof of alternative-route support.
  Optionally add `--weather-days 3` for a WeatherAPI endpoint-only pilot;
  seven days is required for full travel acceptance. Endpoint coverage is
  not full-route weather coverage. The probe does not test all forecasts.
- Confirm vendor production usage rights and credit; confirm map attribution
  and data handling. Public free Open-Meteo is noncommercial; WeatherAPI free
  candidate is only three days. A commercial seven-day provider is outstanding.
- Verify provider-specific timestamps and later-departure approximation:
  TomTom routing uses selected-departure traffic estimates, later comparisons
  reuse the same durations and are labeled as such. OSRM excludes live traffic.
- Complete public/proxy safeguards and real native Android device smoke.
  Only then enable public switches and release.

Status: implementation and simulated/fixture acceptance only. Real provider
calls, EC2 and native device acceptance have **not** been run. No external
service activated, new infrastructure, or paid subscription. P09 private
deployment / live validation is next, then separately approved public rollout.
