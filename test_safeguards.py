"""Offline P07 tests for durable aggregate quotas and safe cache behavior."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch

import requests
from fastapi.testclient import TestClient

from server.gateway import create_app, load_services, VendorResponse, bounded_request
from server.safeguards import (QuotaLedger, GuardError, RateLimiter, ByteCache,
                               CachedWeather, BudgetTransport, response_ttl)
from test_gateway import TOKEN, AUTH, open_meteo_fixture
from test_tomtom_provider import PLACES, long_route
from test_weatherapi_provider import fixture, hour


class QuotaTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "quota.json"
        self.now = datetime(2026, 12, 18, tzinfo=timezone.utc)
        self.ledger = QuotaLedger(self.path, clock=lambda:self.now)
        self.ledger.initialize()

    def test_persistent_and_separate_provider_budgets(self):
        self.ledger.reserve("tomtom", 2, 3, 5)
        restarted = QuotaLedger(self.path, clock=lambda:self.now)
        restarted.reserve("tomtom", 1, 3, 5)
        with self.assertRaisesRegex(GuardError, "^quota$"):
            restarted.reserve("tomtom", 1, 3, 5)
        restarted.reserve("weatherapi", 1, 3, 5)
        state = json.loads(self.path.read_text())
        self.assertEqual(state["providers"]["tomtom"]["daily"],3)
        self.assertEqual(state["providers"]["weatherapi"]["daily"],1)
        self.assertNotIn("coordinates", self.path.read_text())

    def test_utc_daily_monthly_rollover(self):
        self.ledger.reserve("tomtom", 3, 3, 5)
        self.now = datetime(2026,12,19,tzinfo=timezone.utc)
        self.ledger.reserve("tomtom", 2, 3, 5)
        with self.assertRaisesRegex(GuardError,"^quota$"):
            self.ledger.reserve("tomtom",1,3,5)
        self.now = datetime(2027,1,1,tzinfo=timezone.utc)
        self.ledger.reserve("tomtom",3,3,5)
        self.assertEqual(json.loads(self.path.read_text())["providers"]["tomtom"]["monthly"],3)

    def test_missing_corrupt_or_future_ledger_fails_closed(self):
        self.ledger.reserve("tomtom",1,3,5)
        self.now = datetime(2026,12,17,tzinfo=timezone.utc)
        with self.assertRaisesRegex(GuardError,"^ledger_unavailable$"):
            self.ledger.reserve("tomtom",1,3,5)
        self.path.write_text("corrupt")
        with self.assertRaisesRegex(GuardError,"^ledger_unavailable$"):
            self.ledger.reserve("tomtom",1,3,5)
        self.path.unlink()
        with self.assertRaisesRegex(GuardError,"^ledger_unavailable$"):
            self.ledger.reserve("tomtom",1,3,5)

    def test_initialization_does_not_reset_counts(self):
        self.ledger.reserve("tomtom",1,3,5)
        before = self.path.read_bytes()
        with self.assertRaisesRegex(GuardError,"^ledger_exists$"):
            self.ledger.initialize()
        self.assertEqual(before,self.path.read_bytes())

    def test_concurrent_reservations_cannot_overspend(self):
        def spend(_):
            try:
                QuotaLedger(self.path,clock=lambda:self.now).reserve("tomtom",1,5,5)
                return True
            except GuardError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(spend, range(16))),5)


class CacheTests(unittest.TestCase):
    def test_ttl_and_byte_and_item_limits(self):
        now=[0]
        c=ByteCache(max_bytes=12,max_items=2,clock=lambda:now[0])
        c.put("a","1234",5)
        c.put("b","5678",10)
        self.assertEqual(c.get("a"),"1234")
        c.put("c","90",8)
        self.assertIsNone(c.get("b"))
        self.assertLessEqual(c.size,12)
        c.put("oversize","x"*20,5)
        self.assertIsNone(c.get("oversize"))
        now[0]=6
        self.assertIsNone(c.get("a"))

    def test_cache_control_directives(self):
        for headers in ({"Cache-Control":"no-cache"},{"cache-control":"private"},
                        {"Cache-Control":"max-age=60,no-store"},{"Pragma":"no-cache"},
                        {"Vary":"*"},{"Set-Cookie":"x"},{"Expires":"yesterday"},
                        {"Cache-Control":"max-age=bad"}):
            self.assertEqual(response_ttl(headers),0)
        self.assertEqual(response_ttl({"Cache-Control":"max-age=120,s-maxage=60","Age":"10"}),50)
        self.assertEqual(response_ttl({}),600)

    def test_rate_limiter_releases_old_events_and_global_limit(self):
        now=[0]
        limiter=RateLimiter(clock=lambda:now[0],limits={"all":3,"routes":2,"forecast":2})
        self.assertTrue(limiter.allow("routes"))
        self.assertTrue(limiter.allow("routes"))
        self.assertFalse(limiter.allow("routes"))
        self.assertTrue(limiter.allow("forecast"))
        self.assertFalse(limiter.allow("forecast"))
        now[0]=60
        self.assertTrue(limiter.allow("routes"))


class GatewayGuardTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"quota.json"
        QuotaLedger(self.path).initialize()
        self.env={"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_QUOTA_LEDGER":str(self.path),
                  "WR_ROUTING_PROVIDER":"tomtom","TOMTOM_API_KEY":"fake",
                  "WR_TOMTOM_DAILY_LIMIT":"2","WR_TOMTOM_MONTHLY_LIMIT":"2",
                  "WR_WEATHER_PROVIDER":"weatherapi","WEATHERAPI_KEY":"fake",
                  "WR_WEATHERAPI_DAILY_LIMIT":"5","WR_WEATHERAPI_MONTHLY_LIMIT":"5"}
        self.client=TestClient(create_app(load_services(self.env)),headers=AUTH)

    def weather(self, points, days=3):
        return self.client.post("/v1/forecast",json={"points":points,"days":days})

    def test_weather_cache_dedup_and_overlapping_batches(self):
        with patch("server.gateway.bounded_request") as send:
            # Rebuild services so dependency injection captures the mock.
            send.return_value=VendorResponse(200,json.dumps(fixture(hour())).encode(),{})
            self.client=TestClient(create_app(load_services(self.env)),headers=AUTH)
            self.assertEqual(self.weather([[27,42],[27,42]]).status_code,200)
            self.assertEqual(self.weather([[27,42],[28,42]]).status_code,200)
            self.assertEqual(self.weather([[28,42],[27,42]]).status_code,200)
            self.assertEqual(send.call_count,2)
            self.assertEqual(json.loads(self.path.read_text())["providers"]["weatherapi"]["daily"],2)
            self.assertEqual(self.weather([[27,42]],days=2).status_code,200)
            self.assertEqual(send.call_count,3)

    def test_twenty_identical_forecasts_one_vendor_call(self):
        with patch("server.gateway.bounded_request") as send:
            send.return_value=VendorResponse(200,json.dumps(fixture(hour())).encode(),{})
            self.client=TestClient(create_app(load_services(self.env)),headers=AUTH)
            for _ in range(20):
                self.assertEqual(self.weather([[27,42]]).status_code,200)
            self.assertEqual(send.call_count,1)
            self.assertEqual(json.loads(self.path.read_text())["providers"]["weatherapi"]["daily"],1)

    def test_no_cache_headers_and_failed_attempts_consume_quota(self):
        with patch("server.gateway.bounded_request") as send:
            send.return_value=VendorResponse(200,json.dumps(fixture(hour())).encode(),{"Cache-Control":"no-store"})
            self.client=TestClient(create_app(load_services(self.env)),headers=AUTH)
            self.assertEqual(self.weather([[27,42]]).status_code,200)
            self.assertEqual(self.weather([[27,42]]).status_code,200)
            send.side_effect=requests.RequestException("private URL")
            self.assertEqual(self.weather([[27,42]]).status_code,503)
            self.assertEqual(self.weather([[27,42]]).status_code,503)
            self.assertEqual(self.weather([[27,42]]).status_code,503)
            denied=self.weather([[27,42]])
            self.assertEqual(denied.status_code,429)
            self.assertEqual(denied.json()["detail"]["code"],"quota")
            self.assertEqual(send.call_count,5)

    def test_route_no_cache_and_budget_stops_before_transport(self):
        with patch("server.gateway.bounded_request") as send:
            send.return_value=VendorResponse(200,json.dumps({"routes":[long_route()]}).encode(),
                                             {"Cache-Control":"no-cache"})
            self.client=TestClient(create_app(load_services(self.env)),headers=AUTH)
            for _ in range(2):
                self.assertEqual(self.client.post("/v1/routes",json={"places":PLACES}).status_code,200)
            self.assertEqual(self.client.post("/v1/routes",json={"places":PLACES}).status_code,429)
            self.assertEqual(send.call_count,2)

    def test_identical_forecast_inflight_coalesces(self):
        entered,release=Event(),Event()
        def slow(*args,**kwargs):
            entered.set()
            release.wait(5)
            return VendorResponse(200,json.dumps(fixture(hour())).encode(),{})
        with patch("server.gateway.bounded_request",side_effect=slow) as send:
            self.client=TestClient(create_app(load_services(self.env)),headers=AUTH)
            with ThreadPoolExecutor(max_workers=2) as pool:
                a=pool.submit(self.weather,[[27,42]])
                self.assertTrue(entered.wait(2))
                b=pool.submit(self.weather,[[27,42]])
                time.sleep(.1)
                release.set()
                self.assertEqual(a.result(timeout=5).status_code,200)
                self.assertEqual(b.result(timeout=5).status_code,200)
            self.assertEqual(send.call_count,1)

    def test_gateway_rate_limit(self):
        with patch("server.gateway.bounded_request") as send:
            send.return_value=VendorResponse(200,json.dumps({"routes":[long_route()]}).encode(),{})
            self.client=TestClient(create_app(load_services({**self.env,"WR_TOMTOM_DAILY_LIMIT":"100",
                        "WR_TOMTOM_MONTHLY_LIMIT":"100"})),headers=AUTH)
            for _ in range(10):
                self.assertEqual(self.client.post("/v1/routes",json={"places":PLACES}).status_code,200)
            r=self.client.post("/v1/routes",json={"places":PLACES})
            self.assertEqual(r.status_code,429)
            self.assertEqual(r.json()["detail"]["code"],"rate")
            self.assertEqual(send.call_count,10)

    def test_missing_limits_required_and_no_network(self):
        for key in ("WR_QUOTA_LEDGER","WR_TOMTOM_DAILY_LIMIT","WR_WEATHERAPI_MONTHLY_LIMIT"):
            env=dict(self.env)
            env.pop(key)
            with self.assertRaises(ValueError):
                load_services(env)

    def test_open_meteo_budget_counts_locations(self):
        env={**self.env,"WR_WEATHER_PROVIDER":"open-meteo-development",
             "WR_ALLOW_NONCOMMERCIAL_DEV":"1","WR_OPEN_METEO_DAILY_LIMIT":"2",
             "WR_OPEN_METEO_MONTHLY_LIMIT":"2"}
        with patch("server.gateway.bounded_request") as send:
            send.return_value=VendorResponse(200,json.dumps([open_meteo_fixture(),open_meteo_fixture()]).encode(),{})
            self.client=TestClient(create_app(load_services(env)),headers=AUTH)
            self.assertEqual(self.weather([[27,42],[28,42]],7).status_code,200)
            self.assertEqual(self.weather([[29,42]],7).status_code,429)
            self.assertEqual(send.call_count,1)
            self.assertEqual(json.loads(self.path.read_text())["providers"]["open-meteo"]["daily"],2)

    def test_expired_deadline_does_not_start_network(self):
        with patch("server.gateway.requests.request") as call:
            with self.assertRaises(requests.RequestException):
                bounded_request("GET","https://example.com",deadline=0)
            call.assert_not_called()


if __name__=="__main__":
    unittest.main()
