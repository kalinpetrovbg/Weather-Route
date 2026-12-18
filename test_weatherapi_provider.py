"""Offline evaluation tests: no WeatherAPI account, key or network required."""
from datetime import datetime, timezone
import os
import traceback
import unittest
from unittest.mock import Mock, patch

import requests

from backend import FIELDS as CURRENT_FIELDS, reading
from server.providers.weatherapi import (
    FIELDS, FORECAST_URL, FREE_FORECAST_DAYS, MAX_POINTS, WeatherAPIError,
    WeatherAPIProvider, normalize_forecast, require_coverage,
)


def fixture(*hours, zone="Europe/Sofia"):
    return {"location": {"tz_id": zone},
            "forecast": {"forecastday": [{"hour": list(hours)}]}}


def hour(stamp=3600, **changes):
    return {"time_epoch": stamp, "temp_c": -2.5, "feelslike_c": -4.5,
            "humidity": 80, "wind_kph": 25, "gust_kph": 55,
            "vis_km": 0.75, "precip_mm": 1.6, "snow_cm": 2.4,
            "chance_of_rain": 0, "chance_of_snow": 75,
            "condition": {"code": 1219}, **changes}


def response(payload=None, status=200):
    result = Mock(status_code=status)
    result.json.return_value = payload if payload is not None else fixture(hour())
    return result


class NormalizationTests(unittest.TestCase):
    def test_exact_fields_units_and_legacy_reader_contract(self):
        report = normalize_forecast(fixture(hour()))
        hourly = report["hourly"]
        self.assertEqual(set(FIELDS), set(CURRENT_FIELDS))
        self.assertEqual(report["timezone"], "Europe/Sofia")
        self.assertEqual(report["provider"], "weatherapi")
        expected = {"time": [3600], "temperature_2m": [-2.5],
                    "apparent_temperature": [-4.5], "relative_humidity_2m": [80],
                    "precipitation_probability": [75], "wind_speed_10m": [25],
                    "weather_code": [73], "precipitation": [1.6],
                    "wind_gusts_10m": [55], "visibility": [750],
                    "snowfall": [2.4], "weatherapi_condition_code": [1219],
                    "chance_of_rain": [0], "chance_of_snow": [75]}
        self.assertEqual(hourly, expected)
        self.assertEqual(reading(report, 3600)["°C"], -3)

    def test_missing_and_invalid_values_are_null_not_zero(self):
        h = hour(humidity=101, wind_kph=-1, vis_km=float("inf"),
                 chance_of_rain=None, chance_of_snow=20,
                 condition={"code": 999999}, temp_c=True)
        del h["snow_cm"]
        normalized = normalize_forecast(fixture(h))["hourly"]
        for field in ("relative_humidity_2m", "wind_speed_10m", "visibility",
                      "precipitation_probability", "weather_code", "snowfall",
                      "temperature_2m"):
            self.assertEqual(normalized[field], [None], field)
        self.assertEqual(normalized["weatherapi_condition_code"], [999999])

    def test_distinct_probabilities_are_not_summed_assuming_independence(self):
        scenarios = [(20, 40, None), (0, 0, 0), (40, 0, 40),
                     (0, 65, 65), (100, 80, 100), (None, 100, 100),
                     (35, None, None)]
        for rain, snow, expected in scenarios:
            with self.subTest(rain=rain, snow=snow):
                result = normalize_forecast(fixture(hour(chance_of_rain=rain, chance_of_snow=snow)))
                self.assertEqual(result["hourly"]["precipitation_probability"], [expected])

    def test_weather_condition_mapping_keeps_freezing_and_thunder_hazards(self):
        for vendor, wmo in [(1000, 0), (1147, 48), (1168, 56), (1201, 67),
                            (1225, 75), (1246, 82), (1276, 95),
                            (1207, None), (1024, None), (1117, None)]:
            with self.subTest(vendor=vendor):
                result = normalize_forecast(fixture(hour(condition={"code": vendor})))["hourly"]
                self.assertEqual(result["weather_code"], [wmo])
                self.assertEqual(result["weatherapi_condition_code"], [vendor])

    def test_timestamps_use_epoch_not_local_clock_even_across_dst(self):
        first = int(datetime(2026, 10, 25, 0, tzinfo=timezone.utc).timestamp())
        second = first + 3600
        # Both hours display 03:00 local on the fall-back day in Sofia.
        data = fixture(hour(first, time="2026-10-25 03:00"),
                       hour(second, time="2026-10-25 03:00"))
        report = normalize_forecast(data)
        self.assertEqual(report["hourly"]["time"], [first, second])
        require_coverage(report, [first, second])

    def test_malformed_structure_timezone_and_timestamps_rejected(self):
        for bad in (None, {}, fixture(), fixture(hour(), zone="Bad/Timezone"),
                    fixture(hour(), hour()), fixture(hour(7200), hour(3600)),
                    fixture(hour(None)), fixture(hour(True)), fixture(hour("3600"))):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(WeatherAPIError, "^data$"):
                    normalize_forecast(bad)

    def test_missing_hour_or_beyond_horizon_is_not_extrapolated(self):
        report = normalize_forecast(fixture(hour(0), hour(7200), hour(10800)))
        require_coverage(report, [0, 1800, 7200, 12600])
        for stamp in (3600, 12601, -1801, float("nan")):
            with self.assertRaisesRegex(WeatherAPIError, "^range$"):
                require_coverage(report, [stamp])


class TransportTests(unittest.TestCase):
    def test_no_configuration_means_no_request(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(WeatherAPIError, "^configuration$"):
                WeatherAPIProvider()
        with patch.dict(os.environ, {"WEATHERAPI_KEY": "test-key"}, clear=True):
            transport = Mock(return_value=response())
            provider = WeatherAPIProvider(transport=transport)
            provider.forecast([[23.3, 42.7]])
            self.assertEqual(transport.call_args.kwargs["params"]["key"], "test-key")

    def test_coordinate_order_https_free_plan_and_deduplication(self):
        transport = Mock(side_effect=[response(fixture(hour())), response(fixture(hour(7200)))])
        provider = WeatherAPIProvider("unit-test-key", transport=transport)
        results = provider.forecast([[23.3, 42.7], [12.5, 41.9], [23.3, 42.7]])
        self.assertEqual(transport.call_count, 2)
        self.assertEqual(results[0], results[2])
        self.assertEqual(results[1]["hourly"]["time"], [7200])
        args, kwargs = transport.call_args_list[0]
        self.assertEqual(args, (FORECAST_URL,))
        self.assertEqual(kwargs["params"], {"key": "unit-test-key", "q": "42.7,23.3",
                                            "days": FREE_FORECAST_DAYS, "aqi": "no", "alerts": "no"})
        self.assertEqual(kwargs["timeout"], (4, 10))
        self.assertFalse(kwargs["allow_redirects"])

    def test_paid_horizon_is_never_requested_and_inputs_prevalidated(self):
        call = Mock()
        adapter = WeatherAPIProvider("dummy", transport=call)
        for days in (0, 4, 5, 7, True, 2.5):
            with self.assertRaisesRegex(WeatherAPIError, "^plan$"):
                adapter.forecast([[23.3, 42.7]], days=days)
        for points in ([], [[0, 0], [1, 91]], [[181, 0]], [[0, float("nan")]],
                       [[True, 0]], [[1]], [[0, 0]] * (MAX_POINTS + 1)):
            with self.assertRaisesRegex(WeatherAPIError, "^input$"):
                adapter.forecast(points)
        call.assert_not_called()

    def test_shorter_provider_horizon_not_padded_and_trial_extra_days_rejected(self):
        data = fixture(hour())
        transport = Mock(return_value=response(data))
        adapter = WeatherAPIProvider("dummy", transport=transport)
        self.assertEqual(adapter.forecast([[0, 0]])[0]["hourly"]["time"], [3600])
        data["forecast"]["forecastday"] *= 4
        with self.assertRaisesRegex(WeatherAPIError, "^data$"):
            adapter.forecast([[0, 0]])

    def test_rate_quota_auth_and_plan_errors_stop_batch_no_retry(self):
        for status, code, error in [(429, 2012, "rate"), (403, 2007, "quota"),
                                    (403, 2011, "quota"), (401, 2006, "auth"),
                                    (403, 2009, "plan"), (400, 1006, "location"),
                                    (503, 9999, "unavailable")]:
            with self.subTest(code=code):
                transport = Mock(return_value=response({"error": {"code": code,
                                                   "message": "secret-do-not-log"}}, status))
                adapter = WeatherAPIProvider("dummy", transport=transport)
                with self.assertRaisesRegex(WeatherAPIError, f"^{error}$"):
                    adapter.forecast([[0, 0], [1, 1]])
                self.assertEqual(transport.call_count, 1)

    def test_url_credentials_never_in_public_error_or_traceback(self):
        token = "sensitive-fake-token"
        transport = Mock(side_effect=requests.Timeout(f"https://example.invalid/?key={token}"))
        adapter = WeatherAPIProvider(token, transport=transport)
        try:
            adapter.forecast([[0, 0]])
        except WeatherAPIError as error:
            self.assertEqual(str(error), "unavailable")
            self.assertNotIn(token, traceback.format_exc())
            self.assertNotIn(token, repr(adapter))
        else:
            self.fail("expected sanitized exception")
        self.assertEqual(transport.call_count, 1)

    def test_redirect_malformed_json_and_http_error_not_accepted(self):
        for status, expected in [(302, "data"), (200, "data"), (503, "unavailable"),
                                 (429, "rate"), (401, "auth")]:
            result = response(status=status)
            result.json.side_effect = ValueError("private response body")
            adapter = WeatherAPIProvider("dummy", transport=Mock(return_value=result))
            with self.assertRaisesRegex(WeatherAPIError, f"^{expected}$"):
                adapter.forecast([[0, 0]])
