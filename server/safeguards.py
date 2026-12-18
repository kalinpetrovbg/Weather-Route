"""Small-EC2 pilot safeguards: bounded RAM cache, durable quota counts, rate limits."""
from collections import OrderedDict, deque
from contextlib import contextmanager
from datetime import datetime, timezone
import argparse
import fcntl
import json
import os
from pathlib import Path
import tempfile
from threading import Lock
from time import monotonic

CACHE_BYTES = 8 * 1024**2
CACHE_ITEMS = 512
WEATHER_TTL = 600
PROVIDERS = {"tomtom", "weatherapi", "open-meteo"}


class GuardError(Exception):
    """Sanitized API control failure; never exposes paths or keys."""


class QuotaLedger:
    """Atomic JSON ledger with file lock. Contains aggregate UTC counts only."""
    def __init__(self, path, *, clock=None):
        self.path = Path(path).absolute()
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @contextmanager
    def _lock(self):
        try:
            fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "r+") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                yield
        except (OSError, ValueError, TypeError):
            raise GuardError("ledger_unavailable") from None

    def initialize(self):
        """Operator-only, refuse to overwrite existing state."""
        with self._lock():
            if self.path.exists() or self.path.is_symlink():
                raise GuardError("ledger_exists")
            self._write({"version": 1, "providers": {}})

    def _read(self):
        # Never silently create or reset absent/corrupted quota state.
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as file:
            content = file.read(32769)
        if len(content) > 32768:
            raise ValueError
        state = json.loads(content)
        if (not isinstance(state, dict) or set(state) != {"version", "providers"}
                or type(state["version"]) is not int or state["version"] != 1
                or not isinstance(state["providers"], dict)
                or not set(state["providers"]) <= PROVIDERS):
            raise ValueError
        for record in state["providers"].values():
            if not isinstance(record, dict) or set(record) != {"day", "month", "daily", "monthly"}:
                raise ValueError
            day = datetime.strptime(record["day"], "%Y-%m-%d").date()
            if day.isoformat() != record["day"] or record["month"] != record["day"][:7]:
                raise ValueError
            if (any(type(record[k]) is not int or not 0 <= record[k] <= 10**12
                    for k in ("daily", "monthly")) or record["daily"] > record["monthly"]):
                raise ValueError
        return state

    def _write(self, state):
        fd, tmp = tempfile.mkstemp(prefix=".quota-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(state, file, separators=(",", ":"), sort_keys=True)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp, self.path)
            dirfd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def validate(self):
        with self._lock():
            self._read()

    def reserve(self, provider, units, daily_limit, monthly_limit):
        if (provider not in PROVIDERS or type(units) is not int or units <= 0
                or min(daily_limit, monthly_limit) <= 0):
            raise GuardError("ledger_unavailable")
        now = self.clock().astimezone(timezone.utc)
        day, month = now.date().isoformat(), now.strftime("%Y-%m")
        with self._lock():
            state = self._read()
            previous = state["providers"].get(provider)
            if previous and previous["day"] > day:
                raise GuardError("ledger_unavailable")  # Clock moved backwards.
            daily = previous["daily"] if previous and previous["day"] == day else 0
            monthly = previous["monthly"] if previous and previous["month"] == month else 0
            if daily + units > daily_limit or monthly + units > monthly_limit:
                raise GuardError("quota")
            state["providers"][provider] = {"day": day, "month": month,
                                            "daily": daily + units, "monthly": monthly + units}
            self._write(state)  # Durable reservation before any call; never refund errors.


class RateLimiter:
    """Global rolling-window limits, no client identities/IPs retained."""
    def __init__(self, *, clock=monotonic, window=60, limits=None):
        self.clock, self.window = clock, window
        self.limits = limits or {"all": 120, "geocode": 90, "routes": 10, "forecast": 30, "capabilities": 30}
        self.events = {key: deque() for key in self.limits}
        self.lock = Lock()

    def allow(self, scope):
        with self.lock:
            now = self.clock()
            for key in ("all", scope):
                q = self.events[key]
                while q and q[0] <= now - self.window:
                    q.popleft()
                if len(q) >= self.limits[key]:
                    return False
            for key in ("all", scope):
                self.events[key].append(now)
            return True


class ByteCache:
    """LRU with both serialized-byte and item caps; no disk or request history."""
    def __init__(self, max_bytes=CACHE_BYTES, max_items=CACHE_ITEMS, clock=monotonic):
        self.max_bytes, self.max_items, self.clock = max_bytes, max_items, clock
        self.entries = OrderedDict()
        self.size = 0
        self.lock = Lock()

    def _drop(self, key):
        _, raw = self.entries.pop(key)
        self.size -= len(raw)

    def get(self, key):
        with self.lock:
            item = self.entries.get(key)
            if item is None:
                return None
            expiry, raw = item
            if expiry <= self.clock():
                self._drop(key)
                return None
            self.entries.move_to_end(key)
        return json.loads(raw)

    def put(self, key, value, ttl):
        if ttl <= 0:
            return
        raw = json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
        if len(raw) > self.max_bytes:
            return
        with self.lock:
            if key in self.entries:
                self._drop(key)
            now = self.clock()
            for expired in [k for k, (end, _) in self.entries.items() if end <= now]:
                self._drop(expired)
            while self.entries and (self.size + len(raw) > self.max_bytes or
                                    len(self.entries) >= self.max_items):
                self._drop(next(iter(self.entries)))
            self.entries[key] = (now + ttl, raw)
            self.size += len(raw)


def response_ttl(headers, cap=WEATHER_TTL):
    """Honor no-store/no-cache/private and server freshness ceiling."""
    headers = {k.lower(): v for k, v in headers.items()}
    directives = {}
    for value in headers.get("cache-control", "").lower().split(","):
        key, _, arg = value.strip().partition("=")
        directives[key] = arg.strip('"')
    if (set(directives) & {"no-cache", "no-store", "private"}
            or "no-cache" in headers.get("pragma", "").lower()
            or headers.get("vary", "").strip() == "*" or "set-cookie" in headers):
        return 0
    try:
        # Age already spent in upstream intermediary caches.
        age = max(0, int(headers.get("age", "0")))
        for key in ("max-age", "s-maxage"):
            if key in directives:
                cap = min(cap, max(0, int(directives[key]) - age))
        # An expiry header without max-age is not interpreted in this pilot.
        if headers.get("expires") and not set(directives) & {"max-age", "s-maxage"}:
            return 0
    except ValueError:
        return 0
    return cap


class BudgetTransport:
    """Reserve usage before outbound requests, track minimum eligible freshness."""
    def __init__(self, provider, method, ledger, limits, send):
        self.provider, self.method, self.ledger, self.limits, self.send = provider, method, ledger, limits, send
        self.ttl = 0
        self.deadline = None

    def __call__(self, url, **kwargs):
        units = 1
        if self.provider == "open-meteo":
            # Ten variables, <= 7 days, charge each distinct batched location.
            units = len(kwargs["params"]["latitude"].split(","))
        deadline = self.deadline if self.deadline is not None else monotonic() + 45
        if monotonic() >= deadline:
            raise GuardError("deadline")
        self.ledger.reserve(self.provider, units, *self.limits)
        response = self.send(self.method, url, deadline=deadline, **kwargs)
        self.ttl = min(self.ttl, response_ttl(response.headers)) if response.status_code == 200 else 0
        return response


class CachedWeather:
    """Cache only validated normalized forecasts; exact position and day keys."""
    def __init__(self, provider, transport, cache=None):
        self.provider, self.transport = provider, transport
        self.cache = cache or ByteCache()
        self.id, self.max_forecast_days = provider.id, provider.max_forecast_days

    def _key(self, pos, days):
        return (self.id, tuple(pos), days)

    def peek(self, points, days):
        reports = [self.cache.get(self._key(pos, days)) for pos in points]
        return reports if all(r is not None for r in reports) else None

    def forecast(self, points, *, days):
        # Incoming input has already been validated by the gateway.
        unique = list(dict.fromkeys(tuple(pos) for pos in points))
        reports = {pos: self.cache.get(self._key(pos, days)) for pos in unique}
        missing = [pos for pos in unique if reports[pos] is None]
        if missing:
            self.transport.ttl = WEATHER_TTL
            started = monotonic()
            self.transport.deadline = started + 60
            try:
                fetched = self.provider.forecast(missing, days=days)
            finally:
                self.transport.deadline = None
            if len(fetched) != len(missing):
                raise GuardError("data")
            for pos, report in zip(missing, fetched):
                reports[pos] = report
                self.cache.put(self._key(pos, days), report,
                               max(0, self.transport.ttl - (monotonic() - started)))
        return [reports[tuple(pos)] for pos in points]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init"])
    parser.add_argument("--path", required=True)
    args = parser.parse_args()
    QuotaLedger(args.path).initialize()
    print("Quota ledger initialized (aggregate counts only).")


if __name__ == "__main__":
    main()


class ClientRateLimiter:
    """Bounded ephemeral client buckets; trust only the ASGI peer address."""
    def __init__(self, *, clock=monotonic, max_clients=1024):
        import secrets
        self.salt = secrets.token_bytes(32)
        self.clock, self.max_clients = clock, max_clients
        self.clients = {}
        self.lock = Lock()

    def allow(self, host, scope):
        import hmac
        key = hmac.digest(self.salt, host.encode("utf-8"), "sha256")
        now = self.clock()
        with self.lock:
            for old in [k for k, (seen, _) in self.clients.items() if now - seen >= 60]:
                self.clients.pop(old)
            entry = self.clients.get(key)
            if entry is None:
                if len(self.clients) >= self.max_clients:
                    return False  # Do not let new identities evict live buckets.
                limiter = RateLimiter(clock=self.clock, limits={
                    "all": 40, "geocode": 30, "routes": 4,
                    "forecast": 8, "capabilities": 10,
                })
            else:
                _, limiter = entry
            self.clients[key] = (now, limiter)
            return limiter.allow(scope)
