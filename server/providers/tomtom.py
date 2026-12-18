"""Server-only TomTom Orbis Routing API v3 candidate.

Returns the P02 route contract. The active clients continue using OSRM until
the gateway and live acceptance tests are ready.
"""
from bisect import bisect_left
from datetime import datetime, timezone
from math import asin, ceil, cos, isfinite, radians, sin, sqrt
import os

import requests

ROUTING_URL = "https://api.tomtom.com/maps/orbis/routing/routes/calculate"
ATTRIBUTES = "routes.summary,routes.legs.summary,routes.legs.path,routes.progressPoints"
MAX_ALTERNATIVES = 2
MAX_PLACES = 4
MAX_VERTICES = 1_000_000  # Response memory safety, not a route-distance limit.
MAX_SNAP_METRES = 5000  # Same city-to-road snap tolerance as the current OSRM adapter.
SAMPLE_INTERVAL_SECONDS = 2700
MAX_LEG_INTERVALS = 9


class TomTomError(Exception):
    """Stable error code, without raw request or response content."""


def _number(value, minimum=0, maximum=None):
    if type(value) not in (int, float) or value < minimum:
        return False
    if maximum is not None and value > maximum:
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _position(value, error="data"):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not _number(value[0], -180, 180) or not _number(value[1], -90, 90)):
        raise TomTomError(error)
    return list(value)


def _places(places):
    if not isinstance(places, (list, tuple)) or not 2 <= len(places) <= MAX_PLACES:
        raise TomTomError("input")
    normalized = []
    for place in places:
        if not isinstance(place, dict):
            raise TomTomError("input")
        name = place.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 160:
            raise TomTomError("input")
        pos = _position(place.get("pos"), "input")
        if normalized and pos == normalized[-1]["pos"]:
            raise TomTomError("same")
        normalized.append({"name": name, "pos": pos})
    return normalized


def _summary(summary):
    if not isinstance(summary, dict):
        raise TomTomError("data")
    duration, distance = summary.get("travelDurationInSeconds"), summary.get("lengthInMeters")
    if not _number(duration) or duration <= 0 or not _number(distance) or distance <= 0:
        raise TomTomError("data")
    return duration, distance


def _haversine(a, b):
    lon1, lat1, lon2, lat2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * asin(sqrt(min(1, max(0, h))))


def _flatten_legs(legs, expected, last_index):
    """Use the provider's final pathIndex to resolve shared boundary vertices.

    Some representations keep duplicate leg junctions, others omit them.
    Both must end at the last indexed vertex; no blind index shifting.
    """
    if not isinstance(legs, list) or len(legs) != expected:
        raise TomTomError("data")
    raw, joined = [], []
    raw_ends, joined_ends, summaries = [], [], []
    for j, leg in enumerate(legs):
        if not isinstance(leg, dict):
            raise TomTomError("data")
        summary = leg.get("summary")
        duration, distance = _summary(summary)
        waypoint = summary.get("originalWaypointIndexAtEndOfLeg")
        if waypoint is not None and (type(waypoint) is not int or j == expected - 1 or waypoint != j):
            raise TomTomError("data")
        geometry = leg.get("path")
        if not isinstance(geometry, dict) or geometry.get("type") != "LineString":
            raise TomTomError("data")
        coords = geometry.get("coordinates")
        if not isinstance(coords, list) or len(coords) < 2:
            raise TomTomError("data")
        if len(raw) + len(coords) > MAX_VERTICES:
            raise TomTomError("data")
        points = [_position(pos) for pos in coords]
        if all(pos == points[0] for pos in points):
            raise TomTomError("data")
        if raw and _haversine(raw[-1], points[0]) > 5:
            raise TomTomError("data")  # Do not draw a fictional connector.
        shared = bool(joined and joined[-1] == points[0])
        raw.extend(points)
        joined.extend(points[1:] if shared else points)
        raw_ends.append(len(raw) - 1)
        joined_ends.append(len(joined) - 1)
        summaries.append((duration, distance))
    if last_index == len(raw) - 1:
        return raw, raw_ends, summaries
    if last_index == len(joined) - 1:
        return joined, joined_ends, summaries
    raise TomTomError("data")


def _progress(route, geometry, ends, summaries, duration, distance):
    """Build cumulative ETA/distance from vendor progress + legitimate leg totals."""
    progress = route.get("progressPoints")
    if not isinstance(progress, list) or len(progress) < 2:
        raise TomTomError("data")
    anchors = {}
    last = -1
    for point in progress:
        if not isinstance(point, dict):
            raise TomTomError("data")
        idx = point.get("pathIndex")
        elapsed = point.get("travelDurationInSeconds")
        metres = point.get("distanceInMeters")
        if (type(idx) is not int or not last < idx < len(geometry)
                or not _number(elapsed) or not _number(metres)):
            raise TomTomError("data")
        anchors[idx] = (elapsed, metres)
        last = idx
    if anchors.get(0) != (0, 0) or last != len(geometry) - 1:
        raise TomTomError("data")
    if not (abs(anchors[last][0] - duration) <= 1 and abs(anchors[last][1] - distance) <= 1):
        raise TomTomError("data")
    # Guard against quietly disagreeing route/leg totals (allow integer rounding).
    tolerance = len(summaries)
    if (abs(sum(s[0] for s in summaries) - duration) > tolerance
            or abs(sum(s[1] for s in summaries) - distance) > tolerance):
        raise TomTomError("data")
    anchors[last] = (duration, distance)
    seconds = metres = 0
    for end, (leg_duration, leg_distance) in zip(ends[:-1], summaries[:-1]):
        seconds += leg_duration
        metres += leg_distance
        if end in anchors:
            existing = anchors[end]
            if abs(existing[0] - seconds) > tolerance or abs(existing[1] - metres) > tolerance:
                raise TomTomError("data")
        else:
            anchors[end] = (seconds, metres)
    ordered = sorted(anchors.items())
    # Interpolate ONLY within vendor/leg progress anchors, using cumulative
    # distance along the actual road geometry (documented Orbis algorithm).
    elapsed = [0.0] * len(geometry)
    metres_at = [0.0] * len(geometry)
    for (a, (t0, d0)), (b, (t1, d1)) in zip(ordered, ordered[1:]):
        if t1 < t0 or d1 < d0:
            raise TomTomError("data")
        elapsed[a], metres_at[a] = t0, d0
        lengths = [0.0]
        for i in range(a + 1, b + 1):
            lengths.append(lengths[-1] + _haversine(geometry[i - 1], geometry[i]))
        length = lengths[-1]
        if length == 0 and b > a + 1 and (t1 != t0 or d1 != d0):
            raise TomTomError("data")  # Ambiguous stationary interval.
        for offset in range(1, b - a):
            fraction = lengths[offset] / length if length else 0
            elapsed[a + offset] = t0 + (t1 - t0) * fraction
            metres_at[a + offset] = d0 + (d1 - d0) * fraction
        elapsed[b], metres_at[b] = t1, d1
    max_gap = max(ordered[i][1][0] - ordered[i - 1][1][0] for i in range(1, len(ordered)))
    return elapsed, metres_at, anchors, max_gap


def normalize_route(route, places):
    """Normalize documented Orbis v3 geometry and route progress."""
    if not isinstance(route, dict):
        raise TomTomError("data")
    duration, distance = _summary(route.get("summary"))
    progress = route.get("progressPoints")
    if not isinstance(progress, list) or len(progress) < 2 or not isinstance(progress[-1], dict):
        raise TomTomError("data")
    last_index = progress[-1].get("pathIndex")
    if type(last_index) is not int:
        raise TomTomError("data")
    path, ends, summaries = _flatten_legs(route.get("legs"), len(places) - 1, last_index)
    if any(_haversine(path[index], place["pos"]) > MAX_SNAP_METRES
           for index, place in zip([0, *ends], places)):
        raise TomTomError("route")
    elapsed, metres, anchors, max_gap = _progress(route, path, ends, summaries, duration, distance)

    def checkpoint(i, name=None):
        return {"pos": path[i], "name": name or f"km {int(metres[i] / 1000 + 0.5)}",
                "elapsed": int(elapsed[i] + 0.5), "distance": metres[i],
                "pathIndex": i, "etaInterpolated": i not in anchors}

    points = [checkpoint(0, places[0]["name"])]
    start = 0
    for j, end in enumerate(ends):
        leg_duration = elapsed[end] - elapsed[start]
        if leg_duration <= 0:
            raise TomTomError("data")
        count = min(MAX_LEG_INTERVALS, ceil(leg_duration / SAMPLE_INTERVAL_SECONDS))
        sampled = {bisect_left(elapsed, elapsed[start] + leg_duration * i / count, start + 1, end + 1)
                   for i in range(1, count)}
        for idx in sorted(sampled):
            if start < idx < end:
                points.append(checkpoint(idx))
        points.append(checkpoint(end, places[j + 1]["name"]))
        start = end
    return {"distance": distance, "duration": duration, "path": path, "points": points,
            "provider": "tomtom-orbis", "maxProgressGapSeconds": max_gap,
            "etaMethod": "provider-progress-with-geometry-interpolation"}


def normalize_routes(payload, places, max_alternatives=MAX_ALTERNATIVES):
    if not isinstance(payload, dict) or not isinstance(payload.get("routes"), list):
        raise TomTomError("data")
    if not payload["routes"]:
        raise TomTomError("route")
    result = []
    for route in payload["routes"][:max_alternatives + 1]:
        normalized = normalize_route(route, places)
        # Exact identical paths are not distinct driving choices.
        if not any(other["path"] == normalized["path"] for other in result):
            result.append(normalized)
    return result


def _departure(depart):
    if depart is None:
        return "now"
    if type(depart) is not int or not 0 <= depart <= 253402300799:
        raise TomTomError("input")
    try:
        return datetime.fromtimestamp(depart, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        raise TomTomError("input") from None


def _error_code(status, payload):
    detail = payload.get("detailedError") if isinstance(payload, dict) else None
    code = detail.get("code") if isinstance(detail, dict) else None
    if status == 429:
        return "rate"
    if status in (401, 403):
        return "auth"
    if status == 408 or status >= 500 or code == "COMPUTE_TIME_LIMIT_EXCEEDED":
        return "unavailable"
    if code in ("NO_ROUTE_FOUND", "MAP_MATCHING_FAILURE"):
        return "route"
    if code == "BAD_INPUT":
        return "input"
    if status != 200 or detail is not None:
        return "data"
    return None


class TomTomProvider:
    id = "tomtom-orbis"

    def __init__(self, api_key=None, *, transport=None):
        key = os.environ.get("TOMTOM_API_KEY", "") if api_key is None else api_key
        if not isinstance(key, str) or not key.strip():
            raise TomTomError("configuration")
        self._api_key = key.strip()
        self._transport = transport if transport is not None else requests.post

    def alternatives(self, places, *, depart=None, max_alternatives=MAX_ALTERNATIVES,
                     traffic="live"):
        """Request one main route and up to two real alternatives in one POST."""
        places = _places(places)
        if type(max_alternatives) is not int or not 0 <= max_alternatives <= MAX_ALTERNATIVES:
            raise TomTomError("input")
        if traffic not in ("live", "historical"):
            raise TomTomError("input")
        locations = {"origin": {"type": "Point", "coordinates": places[0]["pos"]},
                     "destination": {"type": "Point", "coordinates": places[-1]["pos"]}}
        if len(places) > 2:
            locations["waypoints"] = {"type": "MultiPoint",
                                      "coordinates": [p["pos"] for p in places[1:-1]]}
        body = {"routePlanningLocations": locations, "routeType": "fast",
                "travelMode": "car", "traffic": traffic,
                "departureDateTime": _departure(depart),
                "maxPathAlternativeRoutes": max_alternatives}
        headers = {"TomTom-Api-Key": self._api_key, "TomTom-Api-Version": "3",
                   "Attributes": ATTRIBUTES, "Content-Type": "application/json",
                   "Accept": "application/json"}
        try:
            response = self._transport(ROUTING_URL, headers=headers, json=body,
                                       timeout=(4, 40), allow_redirects=False)
        except requests.RequestException:
            raise TomTomError("unavailable") from None
        try:
            payload = response.json()
        except ValueError:
            raise TomTomError(_error_code(response.status_code, None) or "data") from None
        error = _error_code(response.status_code, payload)
        if error:
            raise TomTomError(error)
        return normalize_routes(payload, places, max_alternatives)
