"""Private, stateless WeatherRoute provider gateway (P06)."""
from contextlib import contextmanager
from dataclasses import dataclass, field
import hmac
import json
import os
import re
from threading import BoundedSemaphore, Event, Lock
from time import monotonic
from typing import Annotated, Literal
from unicodedata import category
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import requests

from .providers.geonames import GeoNamesGeocoder, GeocodingError
from .providers.open_meteo import OpenMeteoDevelopmentProvider, OpenMeteoError
from .providers.tomtom import TomTomProvider, TomTomError
from .providers.weatherapi import WeatherAPIProvider, WeatherAPIError
from .safeguards import (BudgetTransport, CachedWeather, GuardError, QuotaLedger, RateLimiter, ClientRateLimiter)

MAX_BODY_BYTES = 16 * 1024
MAX_VENDOR_BYTES = 8 * 1024**2
MAX_FORECAST_POINTS = 10
API_VERSION = "1"


class VendorResponse:
    def __init__(self, status, raw, headers=None):
        self.status_code = status
        self.raw = raw
        self.headers = headers or {}

    def json(self):
        return json.loads(self.raw)


def bounded_request(method, url, *, deadline=None, **kwargs):
    """Limit decompressed vendor response bytes, including chunked responses."""
    deadline = deadline if deadline is not None else monotonic() + 45
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise requests.RequestException("Vendor deadline exceeded")
    connect, read = kwargs.get("timeout", (4, 15))
    kwargs["timeout"] = (min(connect, remaining), min(read, remaining))
    with requests.request(method, url, stream=True, **kwargs) as response:
        if response.status_code != 200:
            # Preserve the bounded error body for vendor-specific error codes too.
            limit = 64 * 1024
        else:
            limit = MAX_VENDOR_BYTES
        raw = bytearray()
        for chunk in response.iter_content(chunk_size=16384):
            if monotonic() >= deadline:
                raise requests.RequestException("Vendor deadline exceeded")
            if len(raw) + len(chunk) > limit:
                raise requests.RequestException("Vendor response exceeds pilot limit")
            raw.extend(chunk)
        if monotonic() >= deadline:
            raise requests.RequestException("Vendor deadline exceeded")
        return VendorResponse(response.status_code, raw, response.headers)


@dataclass(frozen=True)
class Services:
    geocoder: object | None = None
    router: object | None = None
    weather: object | None = None
    token: str = field(default="", repr=False)
    allowed_origins: tuple[str, ...] = ()
    public_providers: tuple[str, ...] = ()


def load_services(env=None):
    """No default network providers. Only explicit, server-side selections."""
    env = os.environ if env is None else env
    token = env.get("WR_GATEWAY_ACCESS_TOKEN", "")
    geo_path = env.get("WR_GEONAMES_DB", "")
    routing = env.get("WR_ROUTING_PROVIDER", "disabled")
    weather = env.get("WR_WEATHER_PROVIDER", "disabled")
    if routing not in ("disabled", "tomtom"):
        raise ValueError("Invalid WR_ROUTING_PROVIDER")
    if weather not in ("disabled", "weatherapi", "open-meteo-development"):
        raise ValueError("Invalid WR_WEATHER_PROVIDER")
    if token and not re.fullmatch(r"[A-Za-z0-9._~-]{32,128}", token):
        raise ValueError("WR_GATEWAY_ACCESS_TOKEN must be 32–128 URL-safe ASCII characters")
    if (geo_path or routing != "disabled" or weather != "disabled") and not token:
        raise ValueError("A private gateway token is required to enable providers")
    origins = tuple(dict.fromkeys(v.strip() for v in env.get("WR_ALLOWED_ORIGINS", "").split(",") if v.strip()))
    for origin in origins:
        parts = urlsplit(origin)
        if (parts.scheme != "https" or not parts.hostname or parts.path
                or parts.query or parts.fragment or parts.username or parts.password
                or "*" in origin):
            raise ValueError("WR_ALLOWED_ORIGINS must contain exact HTTPS origins")
    # Verify required keys before loading the persistent budget state.
    if routing == "tomtom" and not env.get("TOMTOM_API_KEY", "").strip():
        raise TomTomError("configuration")
    if weather == "weatherapi" and not env.get("WEATHERAPI_KEY", "").strip():
        raise WeatherAPIError("configuration")
    if weather == "open-meteo-development" and env.get("WR_ALLOW_NONCOMMERCIAL_DEV") != "1":
        raise ValueError("Open-Meteo development mode requires explicit non-commercial opt-in")

    ledger = None
    if routing != "disabled" or weather != "disabled":
        path = env.get("WR_QUOTA_LEDGER", "")
        if not path or not os.path.isabs(path):
            raise ValueError("An initialized absolute WR_QUOTA_LEDGER is required")
        ledger = QuotaLedger(path)
        ledger.validate()

    def transport(provider, prefix, method):
        values = []
        for period in ("DAILY", "MONTHLY"):
            name = f"WR_{prefix}_{period}_LIMIT"
            raw = env.get(name, "")
            if not re.fullmatch(r"[1-9][0-9]{0,8}", raw):
                raise ValueError(f"{name} must be an explicit positive integer")
            values.append(int(raw))
        if values[0] > values[1]:
            raise ValueError("Daily budget cannot exceed monthly budget")
        return BudgetTransport(provider, method, ledger, tuple(values), bounded_request)

    router = None
    if routing == "tomtom":
        router = TomTomProvider(api_key=env["TOMTOM_API_KEY"],
                                transport=transport("tomtom", "TOMTOM", "POST"))
    forecast = None
    if weather == "weatherapi":
        guarded = transport("weatherapi", "WEATHERAPI", "GET")
        forecast = CachedWeather(WeatherAPIProvider(api_key=env["WEATHERAPI_KEY"], transport=guarded), guarded)
    elif weather == "open-meteo-development":
        guarded = transport("open-meteo", "OPEN_METEO", "GET")
        forecast = CachedWeather(OpenMeteoDevelopmentProvider(transport=guarded), guarded)
    public = tuple(dict.fromkeys(v.strip() for v in env.get("WR_PUBLIC_PROVIDERS", "").split(",") if v.strip()))
    # Weather candidates do not yet meet the commercial seven-day gate.
    if not set(public) <= {"geocoding", "routing"}:
        raise ValueError("Only validated geocoding/routing are eligible for staged public exposure")
    if public and (env.get("WR_PUBLIC_READY") != "1" or not token or not origins):
        raise ValueError("Public mode requires explicit readiness, private operator token and CORS origins")
    if ("geocoding" in public and not geo_path) or ("routing" in public and router is None):
        raise ValueError("Public provider must be configured")
    return Services(GeoNamesGeocoder(geo_path) if geo_path else None,
                    router, forecast, token, origins, public)


Longitude = Annotated[float, Field(strict=True, ge=-180, le=180, allow_inf_nan=False)]
Latitude = Annotated[float, Field(strict=True, ge=-90, le=90, allow_inf_nan=False)]
Position = tuple[Longitude, Latitude]
Name = Annotated[str, Field(strict=True, min_length=1, max_length=160)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def clean_name(name, minimum=1):
    if any(category(c).startswith("C") for c in name):
        raise ValueError("Invalid name")
    name = name.strip()
    if len(name) < minimum:
        raise ValueError("Invalid name")
    return name


class GeoInput(InputModel):
    name: Annotated[str, Field(strict=True, min_length=2, max_length=80)]
    count: Annotated[int, Field(strict=True, ge=1, le=100)] = 8
    language: Literal["en"] = "en"
    countryCode: Annotated[str, Field(strict=True, pattern=r"^[A-Za-z]{2}$")] | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        return clean_name(value, 2)


class Place(InputModel):
    name: Name
    pos: Position

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        return clean_name(value)


class RoutingInput(InputModel):
    places: Annotated[list[Place], Field(min_length=2, max_length=4)]
    depart: Annotated[int, Field(strict=True, ge=0, le=253402300799)] | None = None
    maxAlternatives: Annotated[int, Field(strict=True, ge=0, le=2)] = 2
    traffic: Literal["live", "historical"] = "live"

    @model_validator(mode="after")
    def distinct_adjacent(self):
        if any(a.pos == b.pos for a, b in zip(self.places, self.places[1:])):
            raise ValueError("Adjacent route locations must differ")
        return self


class WeatherInput(InputModel):
    points: Annotated[list[Position], Field(min_length=1, max_length=MAX_FORECAST_POINTS)]
    days: Annotated[int, Field(strict=True, ge=1, le=7)] = 7


def error(code, status):
    return HTTPException(status_code=status, detail={"code": code})


_PROVIDER_STATUS = {
    "input": 422, "same": 422, "route": 404, "location": 404,
    "range": 422, "plan": 422, "rate": 429, "quota": 429,
    "configuration": 503, "auth": 503, "data": 502, "unavailable": 503,
}


def translated(exc):
    if isinstance(exc, GeocodingError):
        return error("unavailable", 503)
    code = str(exc)
    if code not in _PROVIDER_STATUS:
        code = "unavailable"
    # Upstream auth failures are service failures, never caller auth challenges.
    if code in ("auth", "configuration"):
        code = "unavailable"
    return error(code, _PROVIDER_STATUS[code])


class BoundedBody:
    """Bound even chunked requests before FastAPI parses JSON; no body logging."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))

        async def send_safe(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).extend([
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ])
            await send(message)

        if scope["method"] == "POST":
            ctype = headers.get(b"content-type", b"").split(b";", 1)[0].strip().lower()
            if ctype != b"application/json":
                return await JSONResponse({"detail": {"code": "content_type"}}, 415)(scope, receive, send_safe)
            try:
                declared = int(headers.get(b"content-length", b"0"))
            except ValueError:
                declared = -1
            if declared < 0:
                return await JSONResponse({"detail": {"code": "input"}}, 400)(scope, receive, send_safe)
            if declared > MAX_BODY_BYTES:
                return await JSONResponse({"detail": {"code": "body_too_large"}}, 413)(scope, receive, send_safe)
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    return await JSONResponse({"detail": {"code": "body_too_large"}}, 413)(scope, receive, send_safe)
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            replayed = False

            async def replay():
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            return await self.app(scope, replay, send_safe)
        return await self.app(scope, receive, send_safe)


def create_app(services=None):
    services = load_services() if services is None else services
    app = FastAPI(title="WeatherRoute Gateway", version=API_VERSION, docs_url=None,
                  redoc_url=None, openapi_url=None, debug=False)
    app.add_middleware(BoundedBody)
    if services.allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(services.allowed_origins),
                           allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"],
                           allow_credentials=False)
    # One upstream or database operation at a time on the small EC2 instance.
    work = BoundedSemaphore(1)
    limiter = RateLimiter()
    client_limiter = ClientRateLimiter()
    flight_lock = Lock()
    flights = {}

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _exc):
        return JSONResponse({"detail": {"code": "input"}}, status_code=422)

    def private(request: Request, authorization: Annotated[str | None, Header()] = None):
        if not services.token:
            raise error("disabled", 503)
        scope = request.url.path.rsplit("/", 1)[-1]
        expected = ("Bearer " + services.token).encode("utf-8")
        given = (authorization or "").encode("utf-8")
        operator = hmac.compare_digest(given, expected)
        public_scope = (scope == "capabilities" and bool(services.public_providers)) or (
            {"geocode":"geocoding","routes":"routing"}.get(scope) in services.public_providers)
        # Explicit partial rollout supports anonymous apps without distributing
        # the private operator token. Forecast stays private in this phase.
        if not operator:
            if authorization is not None or not public_scope:
                raise HTTPException(401, detail={"code": "unauthorized"},
                                    headers={"WWW-Authenticate": "Bearer"})
            if request.client is None or not client_limiter.allow(request.client.host, scope):
                raise HTTPException(429, detail={"code": "rate"}, headers={"Retry-After": "60"})
        if not limiter.allow(scope):
            raise HTTPException(429, detail={"code": "rate"}, headers={"Retry-After": "60"})
        return operator

    @contextmanager
    def operation(provider):
        if provider is None:
            raise error("disabled", 503)
        if not work.acquire(blocking=False):
            raise HTTPException(503, detail={"code": "busy"}, headers={"Retry-After": "2"})
        try:
            yield
        except GuardError as exc:
            code = str(exc)
            raise error("quota" if code == "quota" else "data" if code == "data" else "unavailable",
                        429 if code == "quota" else 502 if code == "data" else 503) from None
        except (TomTomError, WeatherAPIError, OpenMeteoError, GeocodingError) as exc:
            raise translated(exc) from None
        finally:
            work.release()

    private_guard = [Depends(private)]

    @app.get("/healthz")
    def health():
        # Liveness only: no vendor calls, DB reads, secrets or server details.
        return {"status": "ok", "apiVersion": API_VERSION}

    @app.get("/v1/capabilities")
    def capabilities(operator: Annotated[bool, Depends(private)]):
        geo = services.geocoder if operator or "geocoding" in services.public_providers else None
        router = services.router if operator or "routing" in services.public_providers else None
        weather = services.weather if operator else None
        return {
            "apiVersion": API_VERSION, "pilot": True,
            "geocoding": "geonames" if geo else "disabled",
            "routing": router.id if router else "disabled",
            "weather": weather.id if weather else "disabled",
            "maxForecastDays": weather.max_forecast_days if weather else 0,
            "maxForecastPointsPerRequest": MAX_FORECAST_POINTS,
            "forecastCache": isinstance(weather, CachedWeather),
            "providerBudgetsRequired": True,
        }

    @app.post("/v1/geocode", dependencies=private_guard)
    def geocode(query: GeoInput):
        with operation(services.geocoder):
            try:
                results = services.geocoder.search(query.name, count=query.count,
                    language=query.language, country_code=query.countryCode)
            except ValueError:
                raise error("input", 422) from None
            return JSONResponse({"provider": "geonames", "results": results})

    @app.post("/v1/routes", dependencies=private_guard)
    def routes(query: RoutingInput):
        with operation(services.router):
            result = services.router.alternatives(
                [p.model_dump(mode="json") for p in query.places], depart=query.depart,
                max_alternatives=query.maxAlternatives, traffic=query.traffic)
            return JSONResponse({"provider": services.router.id, "routes": result})

    def weather_response(query, reports):
        if len(reports) != len(query.points):
            raise error("data", 502)
        return JSONResponse({"provider": services.weather.id, "days": query.days, "reports": [
            {"pos": pos, "report": report} for pos, report in zip(query.points, reports)]})

    @app.post("/v1/forecast", dependencies=private_guard)
    def forecast(query: WeatherInput):
        weather = services.weather
        if weather is None:
            raise error("disabled", 503)
        if query.days > weather.max_forecast_days:
            raise error("plan", 422)  # Never silently downgrade.
        if not isinstance(weather, CachedWeather):
            with operation(weather):
                return weather_response(query, weather.forecast(query.points, days=query.days))
        cached = weather.peek(query.points, query.days)
        if cached is not None:
            return weather_response(query, cached)
        # Exact identical point sets/day requests share one in-flight operation.
        # Followers may consume only validated, cache-eligible results, not
        # responses prohibited by vendor freshness headers.
        key = (tuple(sorted(set(query.points))), query.days)
        with flight_lock:
            event = flights.get(key)
            leader = event is None
            if leader:
                event = flights[key] = Event()
        if not leader:
            if event.wait(2):
                cached = weather.peek(query.points, query.days)
                if cached is not None:
                    return weather_response(query, cached)
            raise HTTPException(503, detail={"code": "busy"}, headers={"Retry-After": "2"})
        try:
            with operation(weather):
                return weather_response(query, weather.forecast(query.points, days=query.days))
        finally:
            with flight_lock:
                flights.pop(key, None)
                event.set()

    return app


app = create_app()
