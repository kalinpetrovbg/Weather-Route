"""Private gateway API tests with synthetic vendor responses only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from unittest.mock import Mock, patch

import requests
from fastapi.testclient import TestClient

from server.gateway import (create_app, Services, load_services, bounded_request,
                            MAX_BODY_BYTES, MAX_VENDOR_BYTES)
from server.providers.tomtom import TomTomProvider, TomTomError
from server.providers.weatherapi import WeatherAPIProvider, WeatherAPIError, FIELDS
from server.providers.geonames import GeoNamesGeocoder, GeocodingError
from server.providers.geonames_import import build_database
from server.safeguards import QuotaLedger
from test_geonames_provider import city
from server.providers.open_meteo import OpenMeteoDevelopmentProvider
from test_tomtom_provider import PLACES, long_route, response as route_response
from test_weatherapi_provider import response as weather_response

TOKEN = "fixture_" + "a" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def geo_stub():
    geo = Mock()
    geo.search.return_value = [{"id": 1, "name": "Burgas", "latitude": 42.5,
                                "longitude": 27.47, "country_code": "BG",
                                "timezone": "Europe/Sofia"}]
    return geo


def open_meteo_fixture():
    return {"timezone": "Europe/Sofia", "hourly": {
        "time": [3600, 7200], **{field: [1, None] for field in FIELDS}}}


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.geo = geo_stub()
        self.route_transport = Mock(return_value=route_response({"routes": [long_route(), long_route(True)]}))
        self.weather_transport = Mock(return_value=weather_response())
        self.router = TomTomProvider("fake-tomtom-key", transport=self.route_transport)
        self.weather = WeatherAPIProvider("fake-weather-key", transport=self.weather_transport)
        self.services = Services(self.geo, self.router, self.weather, TOKEN)
        self.client = TestClient(create_app(self.services), headers=AUTH)

    def test_health_no_calls_or_credentials(self):
        response = self.client.get("/healthz", headers={"Authorization": ""})
        self.assertEqual(response.json(), {"status": "ok", "apiVersion": "1"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.geo.search.assert_not_called()
        self.route_transport.assert_not_called()
        self.weather_transport.assert_not_called()

    def test_default_no_provider_or_token(self):
        client = TestClient(create_app(load_services({})))
        self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(client.post("/v1/geocode", json={"name": "Bur"}).status_code, 503)

    def test_auth_required_and_no_vendor_call(self):
        for authorization in ("", "Bearer wrong", TOKEN):
            response = self.client.post("/v1/routes", json={"places": PLACES},
                                        headers={"Authorization": authorization})
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.route_transport.assert_not_called()

    def test_docs_disabled(self):
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_capabilities_no_keys(self):
        response = self.client.get("/v1/capabilities")
        self.assertEqual(response.json()["maxForecastDays"], 3)
        self.assertEqual(response.json()["routing"], "tomtom-orbis")
        self.assertNotIn(TOKEN, response.text)
        self.assertNotIn("fake-", response.text)

    def test_geocoding_forwards_parameters(self):
        result = self.client.post("/v1/geocode", json={"name": " Bur ", "countryCode": "BG", "count": 5})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["results"][0]["timezone"], "Europe/Sofia")
        self.geo.search.assert_called_once_with("Bur", count=5, country_code="BG", language="en")

    def test_real_local_geonames_fixture_via_gateway(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "city.txt").write_text(city(1,"Burgas","Burgas","Бургас",42.5,27.47,
                                               "BG","39",200000,"Europe/Sofia"), encoding="utf-8")
            (root / "country.txt").write_text("BG\tBGR\t100\tBU\tBulgaria\n")
            (root / "admin.txt").write_text("BG.39\tBurgas\tBurgas\t1\n")
            build_database(root/"city.txt", root/"country.txt", root/"admin.txt",
                           root/"cities.sqlite", max_db_bytes=16*1024**2, reserve_bytes=0)
            client = TestClient(create_app(Services(geocoder=GeoNamesGeocoder(root/"cities.sqlite"),
                                                    token=TOKEN)), headers=AUTH)
            result = client.post("/v1/geocode", json={"name":"Бур","countryCode":"BG"})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["results"][0]["name"], "Burgas")

    def test_routes_preserve_long_alternatives_and_metadata(self):
        response = self.client.post("/v1/routes", json={"places": PLACES, "maxAlternatives": 2})
        self.assertEqual(response.status_code, 200)
        result = response.json()["routes"]
        self.assertEqual([r["distance"] for r in result], [920000, 1040000])
        self.assertEqual(result[0]["points"][-1]["elapsed"], 36000)
        self.assertIn("etaMethod", result[0])
        self.assertEqual(self.route_transport.call_count, 1)
        self.assertNotIn("fake-tomtom-key", response.text)

    def test_weather_three_days_explicit_and_duplicate_alignment(self):
        response = self.client.post("/v1/forecast", json={"points": [[27,42],[27,42]], "days": 3})
        self.assertEqual(response.status_code, 200)
        reports = response.json()["reports"]
        self.assertEqual(len(reports), 2)
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[0]["pos"], [27,42])
        self.assertEqual(reports[0]["report"]["timezone"], "Europe/Sofia")
        self.assertEqual(self.weather_transport.call_count, 1)
        self.assertNotIn("fake-weather-key", response.text)

    def test_no_silent_forecast_downgrade(self):
        response = self.client.post("/v1/forecast", json={"points": [[27,42]]})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"]["code"], "plan")
        self.weather_transport.assert_not_called()

    def test_invalid_requests_do_not_echo_or_call_vendors(self):
        for payload in ({"places": [PLACES[0]]},
                        {"places": [PLACES[0], PLACES[0]]},
                        {"places": [{"name": "secret", "pos": ["12", 41]}, PLACES[1]]},
                        {"places": [{"name": "secret", "pos": [True, 41]}, PLACES[1]]},
                        {"places": [{"name": "secret", "pos": [181, 41]}, PLACES[1]]},
                        {"places": PLACES, "maxAlternatives": 3},
                        {"places": PLACES, "depart": True},
                        {"places": PLACES, "vendorURL": "secret"}):
            with self.subTest(payload=payload):
                response = self.client.post("/v1/routes", json=payload)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("secret", response.text)
        self.route_transport.assert_not_called()
        for points in ([], [[0, 0]]*11, [[0, 100]], [[0, 0, 1]], [[0, "0"]]):
            self.assertEqual(self.client.post("/v1/forecast", json={"points": points}).status_code, 422)
        self.weather_transport.assert_not_called()

    def test_geo_validation(self):
        for payload in ({"name": "  "}, {"name": "a\x00b"}, {"name": "Burgas", "count": 101},
                        {"name": "Burgas", "countryCode": "XXX"}, {"name": "Burgas", "language": "bg"}):
            self.assertEqual(self.client.post("/v1/geocode", json=payload).status_code, 422)
        self.geo.search.assert_not_called()

    def test_json_and_body_limits(self):
        response = self.client.post("/v1/geocode", content="x" * (MAX_BODY_BYTES + 1),
                                    headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.client.post("/v1/geocode", content="text").status_code, 415)
        self.assertEqual(self.client.post("/v1/geocode", content=b"{?",
                         headers={"Content-Type": "application/json"}).status_code, 422)
        self.geo.search.assert_not_called()

    def test_chunked_body_limit_without_content_length(self):
        chunks = iter([b"x" * (MAX_BODY_BYTES // 2)] * 3)
        response = self.client.post("/v1/geocode", content=chunks,
                                    headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 413)

    def test_upstream_errors_are_sanitized_and_no_fallback(self):
        for code, status in (("rate",429),("route",404),("auth",503),("unavailable",503),
                             ("data",502),("fake-secret-key",503)):
            self.router.alternatives = Mock(side_effect=TomTomError(code))
            response = self.client.post("/v1/routes", json={"places": PLACES})
            self.assertEqual(response.status_code, status)
            self.assertNotIn("fake-secret-key", response.text)
        self.geo.search.side_effect = GeocodingError("/private/path")
        self.assertNotIn("/private/path", self.client.post("/v1/geocode", json={"name":"Bur"}).text)

    def test_single_operation_and_release_on_failure(self):
        entered, release = Event(), Event()
        def slow(*args, **kwargs):
            entered.set()
            release.wait(5)
            raise GeocodingError("test")
        self.geo.search.side_effect = slow
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.client.post, "/v1/geocode", json={"name":"Bur"})
            self.assertTrue(entered.wait(3))
            try:
                busy = self.client.post("/v1/routes", json={"places": PLACES})
                self.assertEqual(busy.status_code, 503)
                self.assertEqual(busy.json()["detail"]["code"], "busy")
                self.route_transport.assert_not_called()
            finally:
                release.set()
            self.assertEqual(future.result(timeout=5).status_code, 503)
        self.assertEqual(self.client.post("/v1/routes", json={"places": PLACES}).status_code, 200)

    def test_exact_cors_origins(self):
        client = TestClient(create_app(Services(token=TOKEN, allowed_origins=("https://example.com",))))
        for origin, expected in (("https://example.com",200), ("https://attacker.example",400)):
            response = client.options("/v1/routes", headers={"Origin":origin,
                      "Access-Control-Request-Method":"POST", "Access-Control-Request-Headers":"authorization,content-type"})
            self.assertEqual(response.status_code, expected)
            self.assertEqual("access-control-allow-origin" in response.headers, expected == 200)


class ConfigurationTests(unittest.TestCase):
    def test_explicit_config_required(self):
        for env in ({"WR_ROUTING_PROVIDER":"osrm"}, {"WR_WEATHER_PROVIDER":"auto"},
                    {"WR_GEONAMES_DB":"/tmp/db"}, {"WR_GATEWAY_ACCESS_TOKEN":"short"},
                    {"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_ALLOWED_ORIGINS":"*"},
                    {"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_ALLOWED_ORIGINS":"https://example.com/path"},
                    {"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_WEATHER_PROVIDER":"open-meteo-development"}):
            with self.subTest(env=env):
                with self.assertRaises(ValueError):
                    load_services(env)

    def test_missing_vendor_keys_fail_closed(self):
        with self.assertRaises(TomTomError):
            load_services({"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_ROUTING_PROVIDER":"tomtom"})
        with self.assertRaises(WeatherAPIError):
            load_services({"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_WEATHER_PROVIDER":"weatherapi"})

    def test_environment_token_not_in_repr(self):
        s = load_services({"WR_GATEWAY_ACCESS_TOKEN":TOKEN})
        self.assertNotIn(TOKEN, repr(s))

    def test_open_meteo_explicit_development_preserves_seven_days(self):
        with TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "quota.json")
            QuotaLedger(ledger).initialize()
            service = load_services({"WR_GATEWAY_ACCESS_TOKEN":TOKEN,
                       "WR_WEATHER_PROVIDER":"open-meteo-development","WR_ALLOW_NONCOMMERCIAL_DEV":"1",
                       "WR_QUOTA_LEDGER":ledger,"WR_OPEN_METEO_DAILY_LIMIT":"100",
                       "WR_OPEN_METEO_MONTHLY_LIMIT":"1000"})
            self.assertEqual(service.weather.max_forecast_days, 7)
        transport = Mock(return_value=Mock(status_code=200, **{"json.return_value":open_meteo_fixture()}))
        weather = OpenMeteoDevelopmentProvider(transport=transport)
        client = TestClient(create_app(Services(weather=weather, token=TOKEN)), headers=AUTH)
        result = client.post("/v1/forecast", json={"points":[[27,42],[27,42]],"days":7})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(result.json()["reports"]), 2)
        self.assertEqual(result.json()["reports"][0]["report"]["hourly"]["temperature_2m"], [1,None])
        self.assertEqual(transport.call_args.kwargs["params"]["forecast_days"], 7)
        self.assertEqual(transport.call_count, 1)

    def test_open_meteo_invalid_forecast_rejected(self):
        transport = Mock(return_value=Mock(status_code=200, **{"json.return_value":{"timezone":"Invalid"}}))
        client = TestClient(create_app(Services(weather=OpenMeteoDevelopmentProvider(transport=transport),
                                               token=TOKEN)), headers=AUTH)
        self.assertEqual(client.post("/v1/forecast", json={"points":[[27,42]]}).status_code,502)

    def test_bounded_vendor_stream(self):
        mock = Mock(status_code=200, headers={})
        manager = Mock()
        manager.__enter__ = Mock(return_value=mock)
        manager.__exit__ = Mock(return_value=False)
        with patch("server.gateway.requests.request", return_value=manager) as req:
            mock.iter_content.return_value = [b'{"ok":',b'true}']
            self.assertEqual(bounded_request("GET","https://example.com").json(),{"ok":True})
            self.assertTrue(req.call_args.kwargs["stream"])
            mock.iter_content.return_value = [b"x" * (MAX_VENDOR_BYTES + 1)]
            with self.assertRaises(requests.RequestException):
                bounded_request("GET","https://example.com")


if __name__ == "__main__":
    unittest.main()
