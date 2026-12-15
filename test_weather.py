import unittest
from unittest.mock import patch

from backend import FIELDS, ForecastError, checkpoints, directions, forecast, reading


class RouteTests(unittest.TestCase):
    def test_slow_first_segment(self):
        route = {"geometry": {"coordinates": [[0, 0], [1, 0], [5, 0]]},
                 "legs": [{"duration": 4000, "distance": 50000,
                           "annotation": {"duration": [2300, 1700],
                                          "distance": [10000, 40000]}}]}
        self.assertEqual(checkpoints(route), [([0, 0], 0, 0), ([1, 0], 2300, 10),
                                              ([5, 0], 4000, 50)])

    def test_same_city(self):
        with self.assertRaises(ForecastError):
            directions((1, 2, "UTC"), (1, 2, "UTC"))

    @patch("backend.fetch", return_value={"routes": []})
    def test_disconnected(self, _):
        with self.assertRaises(ForecastError):
            directions((1, 2, "UTC"), (3, 4, "UTC"))

    @patch("backend.fetch", return_value=[{}])
    def test_incomplete_response(self, _):
        with self.assertRaises(ForecastError):
            forecast([(0, 0), (1, 1)])

    def setUp(self):
        hourly = {key: [0, 1] for key in FIELDS}
        hourly.update(time=[0, 3600], precipitation_probability=[None, 42])
        self.item = {"timezone": "Europe/Sofia", "hourly": hourly}

    def test_local_time_and_missing_value(self):
        row = reading(self.item, 1200)
        self.assertIn("02:20", row["Час"])
        self.assertIsNone(row["Валеж %"])
        self.item["timezone"] = "UTC"
        self.assertIn("00:20", reading(self.item, 1200)["Час"])

    def test_nearest_hour(self):
        self.assertEqual(reading(self.item, 1801)["Валеж %"], 42)

    def test_no_extrapolation(self):
        with self.assertRaises(ForecastError):
            reading(self.item, 6000)


class Waypoints(unittest.TestCase):
    def setUp(self):
        self.leg = {"distance": 1000, "duration": 120,
                    "annotation": {"duration": [120], "distance": [1000]}}
        self.route = {"legs": [self.leg, self.leg],
                      "geometry": {"coordinates": [[0, 0], [1, 0], [2, 0]]}}

    def test_stop_once_and_cumulative_time(self):
        self.assertEqual(checkpoints(self.route), [
            ([0, 0], 0, 0), ([1, 0], 120, 1), ([2, 0], 240, 2)])

    @patch("backend.fetch")
    def test_alternatives_and_stop_indices(self, fetch):
        fetch.return_value = {"routes": [self.route, self.route]}
        choices = directions((0, 0, "UTC"), (2, 0, "UTC"), ((1, 0, "UTC"),))
        self.assertEqual([r[2] for r in choices], [[1], [1]])
        self.assertEqual(fetch.call_args.kwargs["alternatives"], "true")

    def test_adjacent_duplicate(self):
        with self.assertRaises(ForecastError):
            directions((0, 0, "UTC"), (2, 0, "UTC"), ((2, 0, "UTC"),))

    def test_missing_geometry(self):
        self.route["geometry"]["coordinates"].pop()
        with self.assertRaises(ForecastError):
            checkpoints(self.route)
