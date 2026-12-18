# P03 — WeatherAPI.com evaluation

**Status:** implemented as a server-only candidate in `server/providers/weatherapi.py`, tested offline. Not enabled, not deployed, and no credentials or real requests used. No new services or subscriptions have been purchased.

## Cost and product compatibility

Official [pricing](https://www.weatherapi.com/pricing) checked on 18 Dec 2026: Free includes 100,000 calls a month, up to 10 requests/second and hourly forecasts for three calendar days (including today). Starter lists seven forecast days and starts at $7/month. The free account is the target for this evaluation; no paid upgrade or top-up is authorized.

WeatherRoute currently lets users select departures up to five days ahead and requests seven days of forecast data to cover travel time. A three-day forecast is not a full replacement: the remaining forecast duration depends on the local time of day and timezone. Keep the existing weather source selected until there is an approved way to preserve the feature, including long journeys.

The pilot sends a standard forecast request for each unique sampled coordinate, because bulk queries are not included in the Free plan. For example, ten unique points per trip would use ten calls, or at most 10,000 such trips/month before other requests and without a shared cache. Thirty unique points would allow about 3,333 trips. Downloads are not the same as trip searches. In-memory request deduplication is local to one invocation; rate limiting, shared cache, request coalescing and a persistent account quota counter must be completed before public use.

## Data normalization

Output: `{"timezone": "...", "hourly": {"time": [...], ...}, "provider": "weatherapi"}`.
All ten P02 weather fields are present as arrays with the same length as the strictly increasing Unix-second timestamps.

| Canonical field | WeatherAPI hourly source | Conversion |
| --- | --- | --- |
| temperature_2m | temp_c | °C, unrounded |
| apparent_temperature | feelslike_c | °C, unrounded |
| relative_humidity_2m | humidity | % |
| precipitation_probability | chance_of_rain, chance_of_snow | known union only when one probability is 0 or 100; otherwise null |
| wind_speed_10m | wind_kph | km/h |
| weather_code | condition.code | approximate WMO group mapping, unsupported values null |
| precipitation | precip_mm | mm |
| wind_gusts_10m | gust_kph | km/h |
| visibility | vis_km | multiply by 1,000 for metres |
| snowfall | snow_cm | cm for the hour, not daily total |
| time | time_epoch | Unix seconds; never reinterpret local time |

The rain/snow union is not guaranteed equivalent to all-precipitation probability; both original probabilities are retained so a future UI can show them separately. Unknown values are null rather than zero. Weather conditions have different taxonomies: ambiguous or unsupported WMO equivalents such as sleet, ice pellets, blizzard and dust are left unknown with the original condition code available. Existing risk logic must not label incomplete data as safe. Review all hazard categories and probability semantics before launch.

`require_coverage(report, timestamps)` rejects uncovered ETA timestamps (including gaps, with the existing 30-minute nearest-hour tolerance). It does not extend a forecast or derive artificial hourly values from a daily average. WeatherAPI may return fewer days or fields than requested; fail or mark missing data rather than fabricating a full forecast.

## Server-only usage

`WeatherAPIProvider` reads `WEATHERAPI_KEY` from the process environment. Pass the key using server environment/secret storage, not a browser URL, repository file, Android build, chat message, or command-line argument. Use only HTTPS to the fixed provider endpoint. Redirects and automatic retries are disabled; exceptions report sanitized error categories (input, configuration, plan, quota, rate, auth, location, data, unavailable, range). Production logging must redact query strings and disable raw HTTP debug logging.

```python
from server.providers.weatherapi import WeatherAPIProvider, require_coverage

# WEATHERAPI_KEY must already be configured on the server.
adapter = WeatherAPIProvider()
reports = adapter.forecast([(23.3, 42.7)], days=3)  # lon, lat
# Downstream code checks every required arrival/departure timestamp:
# require_coverage(reports[0], required_timestamps)
```

This example makes one real request if executed with a key/network. The committed tests do not: run `python -m unittest -v test_weatherapi_provider`. The adapter rejects more than three forecast days and more than 90 supplied points up front, deduplicates valid positions and stops a batch at the first provider error. It returns an aligned list for the future FastAPI gateway, not a publicly accessible API endpoint.

## Activation checklist

- Create/verify a separate WeatherRoute account key if needed and confirm the free-plan entitlement **after** the introductory trial. No credit card or top-ups.
- Test single city and actual route samples at distinct elevations and timezones, including daylight saving, Alpine snowfall, fog, rain and strong winds. Check response horizon and field availability on the actual Free account.
- Evaluate coverage of all required ETA and departure comparisons; maintain the existing longer forecast experience unless the product owner approves a change.
- Complete P06 gateway, P07 shared cache/rate limits/quota guardrails and P08 test matrix; bound total request latency, concurrency and spending. Never silently fall back to another unapproved commercial provider.
- Credit WeatherAPI.com by name in all uses of its data (free-plan terms), verify single-key scope for Web and Android as the same application/service, and update the privacy notice and provider attribution before activation.
- No deployment until the user approves production configuration.

References: [forecast schema](https://www.weatherapi.com/docs/forecast-api/), [weather codes](https://www.weatherapi.com/docs/weather-icons/), [error codes](https://www.weatherapi.com/docs/error-codes/), [terms](https://www.weatherapi.com/terms), [pricing](https://www.weatherapi.com/pricing).
