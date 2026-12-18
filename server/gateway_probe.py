"""Operator-only live acceptance probe through the guarded EC2 gateway."""
import argparse
import json
import os

import requests

CASES = {
    "rome-munich": [("Rome","IT"),("Munich","DE")],
    "sofia-burgas": [("Sofia","BG"),("Burgas","BG")],
    "sofia-berlin": [("Sofia","BG"),("Berlin","DE")],
    "london-istanbul": [("London","GB"),("Istanbul","TR")],
    "nyc-la": [("New York City","US"),("Los Angeles","US")],
}
ORIGINS = {"http://127.0.0.1:8003","https://api.weatherroute.kalin-petrov.com"}


def probe(origin, token, case, weather_days=None, send=requests.request):
    if origin not in ORIGINS or not token or case not in CASES:
        raise ValueError("Invalid probe configuration")

    def call(path, body=None):
        try:
            response = send("GET" if body is None else "POST", origin + path,
                headers={"Authorization":"Bearer "+token}, json=body,
                timeout=(4, 80), allow_redirects=False)
        except requests.RequestException:
            raise RuntimeError("Gateway transport unavailable") from None
        if response.status_code != 200:
            raise RuntimeError(f"Gateway returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise RuntimeError("Unexpected gateway response") from None

    caps = call("/v1/capabilities")
    if caps.get("geocoding") != "geonames" or caps.get("routing") != "tomtom-orbis":
        raise RuntimeError("GeoNames and TomTom must be enabled for this pilot")
    if weather_days and caps.get("maxForecastDays",0) < weather_days:
        raise RuntimeError("Selected weather provider does not cover requested horizon")
    places = []
    for name,country in CASES[case]:
        results = call("/v1/geocode", {"name":name,"countryCode":country,"count":8})["results"]
        if not results or results[0]["country_code"] != country:
            raise RuntimeError("City not found in requested country")
        city = results[0]
        places.append({"name":city["name"],"pos":[city["longitude"],city["latitude"]]})
    response = call("/v1/routes", {"places":places,"maxAlternatives":2,"traffic":"live"})
    routes = response["routes"]
    result = {"case":case,"cities":[p["name"] for p in places],"provider":response["provider"],
              "alternativesReturned":len(routes),
              "routes":[{"km":r["distance"]/1000,"durationSeconds":r["duration"],
                         "pathVertices":len(r["path"]),"checkpointCount":len(r["points"]),
                         "maxProgressGapSeconds":r["maxProgressGapSeconds"]} for r in routes],
              "longAlternativeObserved":len(routes)>1 and all(r["distance"]>100000 for r in routes)}
    if weather_days:
        # One small, explicit forecast probe on endpoints; not full-route coverage.
        report = call("/v1/forecast", {"points":[p["pos"] for p in places],"days":weather_days})
        result["weather"] = {"provider":report["provider"],"requestedDays":weather_days,
                             "pointCount":len(report["reports"]),
                             "hoursPerPoint":[len(p["report"]["hourly"]["time"]) for p in report["reports"]],
                             "fullFiveDayTravelAcceptance":False}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="explicitly spend configured provider quota")
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--origin", choices=ORIGINS, default="http://127.0.0.1:8003")
    parser.add_argument("--weather-days", type=int, choices=range(1,8))
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required for real gateway requests")
    try:
        result = probe(args.origin, os.getenv("WR_GATEWAY_ACCESS_TOKEN",""),
                       args.case,args.weather_days)
    except (RuntimeError, ValueError, KeyError, TypeError):
        parser.exit(1, "Probe failed; check gateway configuration, limits and provider availability.\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
