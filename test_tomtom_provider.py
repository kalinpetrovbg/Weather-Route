"""Orbis v3 contract fixtures: no credentials or real network calls."""
from copy import deepcopy
from datetime import datetime, timezone
import os
import traceback
import unittest
from unittest.mock import Mock, patch

import requests

from server.providers.tomtom import (
    ATTRIBUTES, ROUTING_URL, TomTomError, TomTomProvider, normalize_routes,
)

ROME = {"name": "Rome", "pos": [12.5, 41.9]}
MUNICH = {"name": "Munich", "pos": [11.58, 48.14]}
VIA = {"name": "Innsbruck", "pos": [11.39, 47.27]}
PLACES = [ROME, MUNICH]


def leg(coords, duration, distance, waypoint=None):
    summary = {"travelDurationInSeconds": duration, "lengthInMeters": distance}
    if waypoint is not None:
        summary["originalWaypointIndexAtEndOfLeg"] = waypoint
    return {"summary": summary, "path": {"type": "LineString", "coordinates": coords}}


def progress(index, elapsed, distance):
    return {"pathIndex": index, "travelDurationInSeconds": elapsed,
            "distanceInMeters": distance}


def long_route(alternative=False):
    # Synthetic Orbis v3 fixture, not an actual driving route. Deliberately
    # nonuniform time/road distance progress to verify cumulative ETAs.
    coords = [ROME["pos"], [12.1, 43.1], [11.3, 44.25],
              [10.5 if alternative else 11.1, 45.0], [11.2, 46.0], MUNICH["pos"]]
    duration, distance = (42000, 1040000) if alternative else (36000, 920000)
    return {"summary": {"travelDurationInSeconds": duration, "lengthInMeters": distance},
            "legs": [leg(coords, duration, distance)],
            "progressPoints": [progress(0, 0, 0), progress(1, 900, 60000),
                               progress(3, 24000, 600000), progress(5, duration, distance)]}


def multi_leg(keep_duplicate=False):
    path1 = [ROME["pos"], [11.8, 44.4], VIA["pos"]]
    path2 = [VIA["pos"], [11.6, 47.7], MUNICH["pos"]]
    last = 5 if keep_duplicate else 4
    return {"summary": {"travelDurationInSeconds": 40000, "lengthInMeters": 960000},
            "legs": [leg(path1, 32000, 800000, 0), leg(path2, 8000, 160000)],
            "progressPoints": [progress(0, 0, 0), progress(1, 10000, 320000),
                               # No progress point at waypoint; leg summary supplies it.
                               progress(last - 1, 38000, 920000),
                               progress(last, 40000, 960000)]}


def response(payload=None, status=200):
    return Mock(status_code=status, **{"json.return_value": payload if payload is not None
                                      else {"routes": [long_route()]}})


class RoutingNormalizationTests(unittest.TestCase):
    def test_long_routes_real_alternatives_and_duration(self):
        routes = normalize_routes({"routes": [long_route(), long_route(True)]}, PLACES)
        self.assertEqual(len(routes), 2)
        self.assertEqual([r["distance"] for r in routes], [920000, 1040000])
        self.assertEqual([r["points"][-1]["elapsed"] for r in routes], [36000, 42000])
        for route in routes:
            self.assertEqual(route["points"][0]["pos"], route["path"][0])
            self.assertEqual(route["points"][-1]["pos"], route["path"][-1])
            self.assertEqual(route["points"][-1]["name"], "Munich")
            self.assertLessEqual(len(route["points"]), 10)
            self.assertTrue(all(p["pos"] in route["path"] for p in route["points"]))
            self.assertEqual(route["provider"], "tomtom-orbis")

    def test_very_long_intercontinental_scale_no_distance_limit(self):
        # A long synthetic response >5,000 km. No live vendor calls are implied.
        places = [{"name": "New York", "pos": [-74.0, 40.7]},
                  {"name": "Los Angeles", "pos": [-118.2, 34.0]}]
        coords = [places[0]["pos"], [-87.6, 41.9], [-104.99, 39.74], places[1]["pos"]]
        route = {"summary": {"travelDurationInSeconds": 200000, "lengthInMeters": 5500000},
                 "legs": [leg(coords, 200000, 5500000)],
                 "progressPoints": [progress(0, 0, 0), progress(1, 52000, 1300000),
                                    progress(2, 110000, 2800000), progress(3, 200000, 5500000)]}
        normalized = normalize_routes({"routes": [route]}, places)[0]
        self.assertEqual(normalized["distance"], 5500000)
        self.assertEqual(normalized["points"][-1]["elapsed"], 200000)

    def test_no_fake_alternatives_and_identical_paths_deduped(self):
        r = long_route()
        self.assertEqual(len(normalize_routes({"routes": [r]}, PLACES)), 1)
        self.assertEqual(len(normalize_routes({"routes": [r, deepcopy(r)]}, PLACES)), 1)
        with self.assertRaisesRegex(TomTomError, "^route$"):
            normalize_routes({"routes": []}, PLACES)

    def test_progress_preserves_actual_anchors_and_marks_interpolated_eta(self):
        route = long_route()
        result = normalize_routes({"routes": [route]}, PLACES)[0]
        # Vertex 3 is a real TomTom time anchor; not scaled by total distance.
        checkpoint = next(p for p in result["points"] if p["pathIndex"] == 3)
        self.assertEqual(checkpoint["elapsed"], 24000)
        self.assertEqual(checkpoint["distance"], 600000)
        self.assertFalse(checkpoint["etaInterpolated"])
        estimated = next(p for p in result["points"] if p["pathIndex"] == 2)
        self.assertGreater(estimated["elapsed"], 900)
        self.assertLess(estimated["elapsed"], 24000)
        self.assertTrue(estimated["etaInterpolated"])
        self.assertEqual(result["maxProgressGapSeconds"], 23100)

    def test_interpolation_by_spatial_length_not_vertex_count(self):
        places = [{"name": "A", "pos": [0, 0]}, {"name": "B", "pos": [4, 0]}]
        coords = [[0, 0], [1, 0], [4, 0]]
        route = {"summary": {"travelDurationInSeconds": 18000, "lengthInMeters": 400000},
                 "legs": [leg(coords, 18000, 400000)],
                 "progressPoints": [progress(0, 0, 0), progress(2, 18000, 400000)]}
        result = normalize_routes({"routes": [route]}, places)[0]
        middle = next(p for p in result["points"] if p["pathIndex"] == 1)
        self.assertAlmostEqual(middle["elapsed"], 4500, delta=1)
        self.assertAlmostEqual(middle["distance"], 100000, delta=1)
        self.assertTrue(middle["etaInterpolated"])

    def test_waypoint_retained_once_with_cumulative_leg_eta_and_duplicate_index_modes(self):
        for keep in (False, True):
            with self.subTest(keep_duplicate=keep):
                result = normalize_routes({"routes": [multi_leg(keep)]}, [ROME, VIA, MUNICH])[0]
                self.assertEqual(len(result["path"]), 6 if keep else 5)
                via = [p for p in result["points"] if p["name"] == VIA["name"]]
                self.assertEqual(len(via), 1)
                self.assertEqual(via[0]["pos"], VIA["pos"])
                self.assertEqual(via[0]["elapsed"], 32000)
                self.assertEqual(via[0]["distance"], 800000)
                self.assertFalse(via[0]["etaInterpolated"])
                self.assertEqual(result["points"][-1]["elapsed"], 40000)

    def test_large_geometry_does_not_depend_on_argument_stack_limit(self):
        p = [{"name": "A", "pos": [0, 0]}, {"name": "B", "pos": [10, 0]}]
        n = 130001
        coords = [[10 * i / (n - 1), 0] for i in range(n)]
        route = {"summary": {"travelDurationInSeconds": 36000, "lengthInMeters": 1200000},
                 "legs": [leg(coords, 36000, 1200000)],
                 "progressPoints": [progress(0, 0, 0), progress(n - 1, 36000, 1200000)]}
        result = normalize_routes({"routes": [route]}, p)[0]
        self.assertEqual(len(result["path"]), n)
        self.assertEqual(len(result["points"]), 10)
        self.assertEqual(result["points"][-1]["elapsed"], 36000)

    def test_missing_corrupt_or_unordered_progress_fails_closed(self):
        variants = []
        for field in ("progressPoints", "summary", "legs"):
            r = long_route(); del r[field]; variants.append(r)
        r = long_route(); r["progressPoints"][0]["travelDurationInSeconds"] = 1; variants.append(r)
        r = long_route(); r["progressPoints"][1]["travelDurationInSeconds"] = 25000; variants.append(r)
        r = long_route(); r["progressPoints"][1]["distanceInMeters"] = -1; variants.append(r)
        r = long_route(); r["progressPoints"][1]["pathIndex"] = 6; variants.append(r)
        r = long_route(); r["progressPoints"][-1]["travelDurationInSeconds"] = 35000; variants.append(r)
        r = long_route(); r["legs"][0]["path"]["coordinates"][2] = [190, 0]; variants.append(r)
        r = long_route(); r["legs"][0]["summary"]["lengthInMeters"] = 10; variants.append(r)
        for i, bad in enumerate(variants):
            with self.subTest(variant=i):
                with self.assertRaisesRegex(TomTomError, "^data$"):
                    normalize_routes({"routes": [bad]}, PLACES)

    def test_route_ending_far_from_requested_city_rejected(self):
        route = long_route()
        route["legs"][0]["path"]["coordinates"][-1] = [15, 50]
        with self.assertRaisesRegex(TomTomError, "^route$"):
            normalize_routes({"routes": [route]}, PLACES)

    def test_conflicting_waypoint_order_or_disconnected_geometry_rejected(self):
        for mutate in (lambda r: r["legs"][0]["summary"].update(originalWaypointIndexAtEndOfLeg=1),
                       lambda r: r["legs"][1]["path"]["coordinates"].__setitem__(0, [0, 0]),
                       lambda r: r["progressPoints"].insert(2, progress(2, 22000, 500000))):
            route = multi_leg()
            mutate(route)
            with self.assertRaisesRegex(TomTomError, "^data$"):
                normalize_routes({"routes": [route]}, [ROME, VIA, MUNICH])


class TransportTests(unittest.TestCase):
    def test_server_environment_key_and_single_post_for_alternatives(self):
        with patch.dict(os.environ, {"TOMTOM_API_KEY": "test-key"}, clear=True):
            transport = Mock(return_value=response({"routes": [long_route(), long_route(True)]}))
            provider = TomTomProvider(transport=transport)
            routes = provider.alternatives(PLACES)
        self.assertEqual(len(routes), 2)
        self.assertEqual(transport.call_count, 1)
        args, kwargs = transport.call_args
        self.assertEqual(args, (ROUTING_URL,))
        self.assertEqual(kwargs["headers"]["TomTom-Api-Key"], "test-key")
        self.assertEqual(kwargs["headers"]["TomTom-Api-Version"], "3")
        self.assertEqual(kwargs["headers"]["Attributes"], ATTRIBUTES)
        self.assertEqual(kwargs["json"]["maxPathAlternativeRoutes"], 2)
        self.assertEqual(kwargs["json"]["routeType"], "fast")
        self.assertEqual(kwargs["json"]["departureDateTime"], "now")
        self.assertEqual(kwargs["json"]["traffic"], "live")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], (4, 40))
        self.assertNotIn("waypoints", kwargs["json"]["routePlanningLocations"])
        self.assertNotIn("test-key", repr(kwargs["json"]))

    def test_departure_timezone_and_ordered_waypoints(self):
        transport = Mock(return_value=response({"routes": [multi_leg()]}))
        depart = int(datetime(2026, 12, 19, 8, tzinfo=timezone.utc).timestamp())
        TomTomProvider("dummy", transport=transport).alternatives(
            [ROME, VIA, MUNICH], depart=depart, max_alternatives=0, traffic="historical")
        body = transport.call_args.kwargs["json"]
        self.assertEqual(body["departureDateTime"], "2026-12-19T08:00:00+00:00")
        self.assertEqual(body["maxPathAlternativeRoutes"], 0)
        self.assertEqual(body["traffic"], "historical")
        self.assertEqual(body["routePlanningLocations"], {
            "origin": {"type": "Point", "coordinates": ROME["pos"]},
            "waypoints": {"type": "MultiPoint", "coordinates": [VIA["pos"]]},
            "destination": {"type": "Point", "coordinates": MUNICH["pos"]}})

    def test_invalid_requests_rejected_before_network(self):
        transport = Mock()
        adapter = TomTomProvider("dummy", transport=transport)
        for places in ([], [ROME], [ROME] * 5, [ROME, {"name": "X", "pos": [0, 91]}],
                       [ROME, {"name": "X", "pos": [True, 0]}]):
            with self.assertRaisesRegex(TomTomError, "^input$"):
                adapter.alternatives(places)
        with self.assertRaisesRegex(TomTomError, "^same$"):
            adapter.alternatives([ROME, ROME])
        for kwargs in ({"max_alternatives": 3}, {"max_alternatives": True},
                       {"depart": -1}, {"depart": "tomorrow"}, {"traffic": "other"}):
            with self.assertRaisesRegex(TomTomError, "^input$"):
                adapter.alternatives(PLACES, **kwargs)
        transport.assert_not_called()
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(TomTomError, "^configuration$"):
                TomTomProvider()

    def test_provider_errors_not_retried_and_details_sanitized(self):
        for status, code, error in [(429, "RATE", "rate"), (403, "UNAUTHORIZED", "auth"),
                                    (400, "NO_ROUTE_FOUND", "route"),
                                    (400, "MAP_MATCHING_FAILURE", "route"),
                                    (400, "BAD_INPUT", "input"),
                                    (500, "COMPUTE_TIME_LIMIT_EXCEEDED", "unavailable"),
                                    (502, "ERROR", "unavailable"), (302, "OTHER", "data")]:
            with self.subTest(status=status, code=code):
                transport = Mock(return_value=response({"detailedError": {
                    "code": code, "message": "secret-do-not-log"}}, status))
                adapter = TomTomProvider("dummy", transport=transport)
                with self.assertRaisesRegex(TomTomError, f"^{error}$"):
                    adapter.alternatives(PLACES)
                self.assertEqual(transport.call_count, 1)

    def test_network_exception_and_malformed_json_are_sanitized(self):
        token = "unit-test-secret"
        transport = Mock(side_effect=requests.Timeout(token))
        provider = TomTomProvider(token, transport=transport)
        try:
            provider.alternatives(PLACES)
        except TomTomError as error:
            self.assertEqual(str(error), "unavailable")
            self.assertNotIn(token, traceback.format_exc())
            self.assertNotIn(token, repr(provider))
        else:
            self.fail("expected sanitized exception")
        result = response()
        result.json.side_effect = ValueError(token)
        with self.assertRaisesRegex(TomTomError, "^data$"):
            TomTomProvider(token, transport=Mock(return_value=result)).alternatives(PLACES)


class LiveProbeTests(unittest.TestCase):
    def test_requires_explicit_live_flag_before_initializing_provider(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from server.providers import tomtom_probe
        with patch.object(tomtom_probe, "TomTomProvider") as provider, redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as exc:
                tomtom_probe.main([])
            self.assertEqual(exc.exception.code, 2)
            provider.assert_not_called()

    def test_probe_prints_safe_metrics_only_after_explicit_live_opt_in(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import json
        from server.providers import tomtom_probe
        with patch.object(tomtom_probe, "TomTomProvider") as provider, redirect_stdout(StringIO()) as out:
            provider.return_value.alternatives.return_value = normalize_routes(
                {"routes": [long_route()]}, PLACES)
            self.assertEqual(tomtom_probe.main(["--live", "--case", "rome-munich"]), 0)
            provider.return_value.alternatives.assert_called_once()
            result = json.loads(out.getvalue())
            self.assertEqual(result["routes_returned"], 1)
            self.assertEqual(result["routes"][0]["distance_km"], 920)
            self.assertNotIn("path", result["routes"][0])
