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
