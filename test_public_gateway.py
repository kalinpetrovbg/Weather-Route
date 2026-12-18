import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from server.gateway import create_app, load_services, Services
from server.safeguards import ClientRateLimiter, QuotaLedger
from server.gateway_probe import probe
from server.providers.tomtom import TomTomProvider
from server.providers.weatherapi import WeatherAPIProvider
from test_gateway import geo_stub, AUTH, TOKEN
from test_tomtom_provider import PLACES, long_route, response as route_response
from test_weatherapi_provider import response as weather_response


class StagedPublicTests(unittest.TestCase):
    def setUp(self):
        self.geo=geo_stub()
        self.router=TomTomProvider("fake",transport=Mock(return_value=route_response({"routes":[long_route()]})))
        self.weather=WeatherAPIProvider("fake",transport=Mock(return_value=weather_response()))
        self.allowed=("https://kalinpetrovbg.github.io","https://appassets.androidplatform.net")

    def test_public_capabilities_hide_unapproved_providers(self):
        client=TestClient(create_app(Services(self.geo,self.router,self.weather,TOKEN,self.allowed,("geocoding",))))
        cap=client.get("/v1/capabilities").json()
        self.assertEqual(cap["geocoding"],"geonames")
        self.assertEqual(cap["routing"],"disabled")
        self.assertEqual(cap["weather"],"disabled")
        self.assertEqual(client.post("/v1/geocode",json={"name":"Bur"}).status_code,200)
        self.assertEqual(client.post("/v1/routes",json={"places":PLACES}).status_code,401)
        self.assertEqual(client.post("/v1/forecast",json={"points":[[27,42]],"days":3}).status_code,401)
        self.assertEqual(client.get("/v1/capabilities",headers=AUTH).json()["weather"],"weatherapi")
        self.assertEqual(client.get("/v1/capabilities",headers={"Authorization":"Bearer wrong"}).status_code,401)

    def test_public_routing_rate_fails_closed_and_keeps_quota_gate(self):
        client=TestClient(create_app(Services(self.geo,self.router,None,TOKEN,self.allowed,("routing",))))
        for _ in range(4):
            self.assertEqual(client.post("/v1/routes",json={"places":PLACES}).status_code,200)
        self.assertEqual(client.post("/v1/routes",json={"places":PLACES}).status_code,429)
        self.assertEqual(self.router._transport.call_count,4)

    def test_public_enable_requires_config_and_never_weather(self):
        for env in (
            {"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_PUBLIC_PROVIDERS":"weather"},
            {"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_PUBLIC_PROVIDERS":"geocoding"},
            {"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_PUBLIC_PROVIDERS":"geocoding",
             "WR_PUBLIC_READY":"1","WR_ALLOWED_ORIGINS":self.allowed[0]},
        ):
            with self.assertRaises(ValueError):
                load_services(env)
        with TemporaryDirectory() as tmp:
            env={"WR_GATEWAY_ACCESS_TOKEN":TOKEN,"WR_PUBLIC_PROVIDERS":"geocoding",
                 "WR_PUBLIC_READY":"1","WR_ALLOWED_ORIGINS":self.allowed[0],
                 "WR_GEONAMES_DB":str(Path(tmp)/"cities.sqlite")}
            self.assertEqual(load_services(env).public_providers,("geocoding",))

    def test_bounded_ephemeral_clients(self):
        now=[0]
        limiter=ClientRateLimiter(clock=lambda:now[0],max_clients=2)
        self.assertTrue(limiter.allow("a","routes"))
        self.assertTrue(limiter.allow("b","routes"))
        self.assertFalse(limiter.allow("c","routes"))
        now[0]=60
        self.assertTrue(limiter.allow("c","routes"))
        self.assertNotIn("c",limiter.clients)

    def test_gateway_probe_counts_only_explicit_case_and_does_not_expose_token(self):
        data=[{"geocoding":"geonames","routing":"tomtom-orbis","maxForecastDays":3},
              {"results":[{"name":"Rome","country_code":"IT","latitude":41.9,"longitude":12.5}]},
              {"results":[{"name":"Munich","country_code":"DE","latitude":48.14,"longitude":11.58}]},
              {"provider":"tomtom-orbis","routes":[{"distance":920000,"duration":36000,
               "path":[[12.5,41.9],[11.58,48.14]],"points":[{},{}],"maxProgressGapSeconds":36000}]}]
        send=Mock(side_effect=[Mock(status_code=200,**{"json.return_value":v}) for v in data])
        result=probe("http://127.0.0.1:8003",TOKEN,"rome-munich",send=send)
        self.assertEqual(send.call_count,4)
        self.assertFalse(result["longAlternativeObserved"])
        self.assertNotIn(TOKEN,str(result))
        self.assertTrue(all(c.kwargs["allow_redirects"] is False for c in send.call_args_list))
        with self.assertRaises(ValueError):
            probe("https://unknown.example",TOKEN,"rome-munich",send=send)


if __name__=="__main__":
    unittest.main()
