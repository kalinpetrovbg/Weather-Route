"""Explicit opt-in live acceptance probe; no API call without --live."""
import argparse
import json

from .tomtom import TomTomError, TomTomProvider

CASES = {
    "rome-munich": [("Rome", 12.5, 41.9), ("Munich", 11.58, 48.14)],
    "sofia-burgas": [("Sofia", 23.32, 42.7), ("Burgas", 27.47, 42.5)],
    "sofia-berlin": [("Sofia", 23.32, 42.7), ("Berlin", 13.405, 52.52)],
    "london-istanbul": [("London", -0.1276, 51.5072), ("Istanbul", 28.9784, 41.0082)],
    "new-york-los-angeles": [("New York", -74.006, 40.713), ("Los Angeles", -118.244, 34.052)],
    "rome-innsbruck-munich": [("Rome", 12.5, 41.9), ("Innsbruck", 11.39, 47.27),
                             ("Munich", 11.58, 48.14)],
}


def main(argv=None):
    parser = argparse.ArgumentParser(description="One live TomTom Orbis routing request.")
    parser.add_argument("--live", action="store_true", help="Explicitly allow one real API request.")
    parser.add_argument("--case", choices=CASES, default="rome-munich")
    parser.add_argument("--depart-epoch", type=int)
    parser.add_argument("--traffic", choices=("live", "historical"), default="live")
    args = parser.parse_args(argv)
    if not args.live:
        parser.error("--live is required to send a real request and consume quota")
    places = [{"name": name, "pos": [lon, lat]} for name, lon, lat in CASES[args.case]]
    try:
        routes = TomTomProvider().alternatives(places, depart=args.depart_epoch, traffic=args.traffic)
    except TomTomError as error:
        print(json.dumps({"case": args.case, "error": str(error)}))
        return 1
    print(json.dumps({"case": args.case, "routes_returned": len(routes), "routes": [
        {"distance_km": round(route["distance"] / 1000, 1),
         "duration_minutes": round(route["duration"] / 60, 1),
         "vertices": len(route["path"]), "weather_points": len(route["points"]),
         "interpolated_weather_points": sum(p["etaInterpolated"] for p in route["points"]),
         "max_progress_gap_seconds": route["maxProgressGapSeconds"]}
        for route in routes]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
