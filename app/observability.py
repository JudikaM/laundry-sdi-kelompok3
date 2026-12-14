"""Observability untuk aplikasi kecil.

- Log JSON per request: time, service, env, version, request_id, method, route, status, duration_ms.
- Request ID: diambil dari header X-Request-ID (bila formatnya aman) atau dibuat baru, lalu
  dikirim balik di header respons agar transaksi bisa ditelusuri di log.
- Span sederhana: tahap request dan operasi penyimpanan dicatat dengan span_id dan parent_id,
  lalu ikut di log request yang sama. Ini tracing DI DALAM SATU APLIKASI, bukan distributed
  tracing antarlayanan.
- Metrik dan alert: dihitung dari sampel request di memori proses (sliding window). Karena
  disimpan di memori, metrik mulai dari nol lagi setiap kali container diganti.
"""

from __future__ import annotations

import json
import logging
import logging.config
import math
import re
import secrets
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from app.config import Settings

LOGGER_NAME = "laundry"
logger = logging.getLogger(LOGGER_NAME)

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

# Route operasional tidak dihitung di metrik bisnis.
OPS_ROUTES = frozenset(
    {
        "/health",
        "/ready",
        "/version",
        "/metrics",
        "/dashboard",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/openapi.json",
    }
)
# Route yang dipanggil berkala (healthcheck, polling dashboard) dicatat di level DEBUG.
QUIET_ROUTES = frozenset({"/health", "/ready", "/metrics"})


# --------------------------------------------------------------------------- log JSON
class StdoutHandler(logging.StreamHandler):
    """StreamHandler yang selalu menulis ke sys.stdout saat ini (container membaca stdout)."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)

    @property
    def stream(self):  # type: ignore[override]
        return sys.stdout

    @stream.setter
    def stream(self, _value) -> None:
        pass


class JsonFormatter(logging.Formatter):
    def __init__(self, static_fields: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.static_fields = static_fields or {}

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            **self.static_fields,
            "logger": record.name,
            "message": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def log_config(settings: Settings) -> dict[str, Any]:
    static = {
        "service": settings.service_name,
        "env": settings.app_env,
        "version": settings.app_version,
    }
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"json": {"()": f"{__name__}.JsonFormatter", "static_fields": static}},
        "handlers": {"stdout": {"()": f"{__name__}.StdoutHandler", "formatter": "json"}},
        "loggers": {
            LOGGER_NAME: {"handlers": ["stdout"], "level": settings.log_level, "propagate": False},
            "uvicorn": {"handlers": ["stdout"], "level": "INFO", "propagate": False},
            "uvicorn.error": {"level": "INFO"},
            "uvicorn.access": {"handlers": [], "level": "WARNING", "propagate": False},
        },
    }


def setup_logging(settings: Settings) -> None:
    logging.config.dictConfig(log_config(settings))


def log_event(level: int, message: str, **fields: Any) -> None:
    logger.log(level, message, extra={"fields": fields})


def iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="seconds") if ts else None


# --------------------------------------------------------------------------- span
@dataclass
class RequestTrace:
    request_id: str
    started: float = field(default_factory=time.perf_counter)
    spans: list[dict[str, Any]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add_span(self, item: dict[str, Any]) -> None:
        with self._lock:
            self.spans.append(item)


_current_trace: ContextVar[RequestTrace | None] = ContextVar("laundry_trace", default=None)
_current_span: ContextVar[str | None] = ContextVar("laundry_span", default=None)


def new_span_id() -> str:
    return secrets.token_hex(8)


def current_request_id() -> str:
    trace = _current_trace.get()
    return trace.request_id if trace else "-"


@contextmanager
def span(name: str, **attrs: Any) -> Iterator[None]:
    """Catat durasi satu tahap sebagai span anak dari span yang sedang aktif."""
    trace = _current_trace.get()
    if trace is None:  # di luar request (mis. perintah CLI): tidak dicatat
        yield
        return
    span_id = new_span_id()
    parent_id = _current_span.get()
    token = _current_span.set(span_id)
    start = time.perf_counter()
    status = "ok"
    try:
        yield
    except BaseException:
        status = "error"
        raise
    finally:
        end = time.perf_counter()
        _current_span.reset(token)
        trace.add_span(
            {
                "span_id": span_id,
                "parent_id": parent_id,
                "name": name,
                "start_ms": round((start - trace.started) * 1000, 3),
                "duration_ms": round((end - start) * 1000, 3),
                "status": status,
                **attrs,
            }
        )


# --------------------------------------------------------------------------- metrik
@dataclass(frozen=True)
class Sample:
    ts: float
    method: str
    route: str
    status: int
    duration_ms: float
    request_id: str


def is_business_route(route: str) -> bool:
    return route not in OPS_ROUTES and not route.startswith("/static")


def is_client_error(status: int) -> bool:
    return 400 <= status < 500


def percentile_nearest_rank(values: list[float], pct: float) -> float | None:
    """Persentil metode nearest-rank: urutkan, lalu ambil elemen ke-ceil(pct/100 x n)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


class MetricsStore:
    """Sampel request bisnis di memori proses (uvicorn 1 worker) dan evaluasi aturan alert."""

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.time) -> None:
        self.settings = settings
        self._clock = clock
        self._lock = threading.Lock()
        self._samples: deque[Sample] = deque(maxlen=100_000)
        self._lifetime: Counter[str] = Counter()
        self._started_at = clock()
        self._last_business_ts: float | None = None
        self._alert_state: dict[str, tuple[str, float]] = {}

    def record(
        self, *, method: str, route: str, status: int, duration_ms: float, request_id: str
    ) -> None:
        if not is_business_route(route):
            return
        now = self._clock()
        with self._lock:
            self._samples.append(
                Sample(now, method, route, status, round(duration_ms, 3), request_id)
            )
            self._last_business_ts = now
            self._lifetime["requests"] += 1
            if is_client_error(status):
                self._lifetime["client_errors_4xx"] += 1
            elif status >= 500:
                self._lifetime["server_errors_5xx"] += 1
            self._prune(now)

    def _prune(self, now: float) -> None:
        cutoff = now - self.settings.metrics_window_seconds
        while self._samples and self._samples[0].ts < cutoff:
            self._samples.popleft()

    def evaluate(self) -> dict[str, Any]:
        """Hitung metrik window saat ini dan status alert (dipakai /metrics dan loop alert)."""
        s = self.settings
        now = self._clock()
        with self._lock:
            self._prune(now)
            samples = list(self._samples)
            last_ts = self._last_business_ts
            lifetime = dict(self._lifetime)

        client_errors = [x for x in samples if is_client_error(x.status)]
        valid = [x for x in samples if not is_client_error(x.status)]
        server_errors = [x for x in valid if x.status >= 500]
        durations = [x.duration_ms for x in valid]
        p95 = percentile_nearest_rank(durations, 95)
        error_rate = _ratio(len(server_errors), len(valid))

        if last_ts is None or now - last_ts > s.stale_after_seconds:
            data_state = "STALE"
        elif len(valid) < s.alert_min_samples:
            data_state = "INSUFFICIENT_DATA"
        else:
            data_state = "OK"

        alerts = [
            self._rule(
                "HIGH_ERROR_RATE",
                "error 5xx / request valid",
                error_rate,
                s.alert_error_rate,
                data_state,
                now,
            ),
            self._rule(
                "HIGH_LATENCY_P95",
                "P95 latency request valid (ms)",
                p95,
                s.alert_p95_ms,
                data_state,
                now,
            ),
        ]
        if data_state != "OK":
            status = data_state
        elif any(a["state"] == "FIRING" for a in alerts):
            status = "FIRING"
        else:
            status = "OK"

        observed = min(s.metrics_window_seconds, max(now - self._started_at, 1.0))
        recent_errors = [
            {
                "time": iso(x.ts),
                "method": x.method,
                "route": x.route,
                "status": x.status,
                "request_id": x.request_id,
            }
            for x in reversed(server_errors[-10:])
        ]
        return {
            "generated_at": iso(now),
            "status": status,
            "fault_mode": s.fault_mode or None,
            "window_seconds": s.metrics_window_seconds,
            "window": {
                "requests_total": len(samples),
                "client_errors_4xx": len(client_errors),
                "valid_requests": len(valid),
                "server_errors_5xx": len(server_errors),
                "success_rate": _ratio(len(valid) - len(server_errors), len(valid)),
                "error_rate": error_rate,
                "p50_ms": percentile_nearest_rank(durations, 50),
                "p95_ms": p95,
                "throughput_rps": round(len(valid) / observed, 3),
            },
            "thresholds": {
                "min_samples": s.alert_min_samples,
                "error_rate": s.alert_error_rate,
                "p95_ms": s.alert_p95_ms,
                "stale_after_seconds": s.stale_after_seconds,
            },
            "alerts": alerts,
            "routes": self._routes(samples),
            "recent_errors": recent_errors,
            "last_request_at": iso(last_ts),
            "started_at": iso(self._started_at),
            "lifetime": lifetime,
            "definitions": self.definitions(),
        }

    def _rule(
        self,
        name: str,
        description: str,
        value: float | None,
        threshold: float,
        data_state: str,
        now: float,
    ) -> dict[str, Any]:
        if data_state != "OK":
            state = data_state
        elif value is not None and value > threshold:
            state = "FIRING"
        else:
            state = "OK"
        with self._lock:
            previous = self._alert_state.get(name)
            if previous is None or previous[0] != state:
                self._alert_state[name] = (state, now)
                since = now
                changed = previous is not None or state == "FIRING"
            else:
                since = previous[1]
                changed = False
        if changed:
            log_event(
                logging.WARNING if state == "FIRING" else logging.INFO,
                f"alert {name} {state}",
                event="alert_state_change",
                rule=name,
                state=state,
                previous=previous[0] if previous else None,
                value=value,
                threshold=threshold,
            )
        return {
            "rule": name,
            "description": description,
            "state": state,
            "value": value,
            "threshold": threshold,
            "since": iso(since),
        }

    @staticmethod
    def _routes(samples: list[Sample]) -> list[dict[str, Any]]:
        groups: dict[str, list[Sample]] = defaultdict(list)
        for x in samples:
            groups[f"{x.method} {x.route}"].append(x)
        rows = []
        for key, items in sorted(groups.items()):
            valid = [i.duration_ms for i in items if not is_client_error(i.status)]
            rows.append(
                {
                    "route": key,
                    "requests": len(items),
                    "client_errors_4xx": sum(is_client_error(i.status) for i in items),
                    "server_errors_5xx": sum(i.status >= 500 for i in items),
                    "p95_ms": percentile_nearest_rank(valid, 95),
                }
            )
        return rows

    def definitions(self) -> dict[str, str]:
        s = self.settings
        return {
            "window": (
                f"sliding window {s.metrics_window_seconds} detik terakhir, disimpan di memori "
                "proses (mulai dari nol lagi saat container diganti)"
            ),
            "cakupan": (
                "hanya route bisnis; /health, /ready, /version, /metrics, /dashboard, /docs, "
                "dan /static tidak dihitung"
            ),
            "request_valid": (
                "request bisnis selain 4xx. 4xx = kesalahan input klien, dipisah dari "
                "gangguan layanan"
            ),
            "success_rate": "(request valid - 5xx) / request valid",
            "error_rate": "5xx / request valid (denominator = request valid)",
            "p95": (
                "nearest-rank: urutkan durasi request valid, ambil elemen ke-ceil(0.95 x n); "
                "durasi diukur di server dari request masuk sampai respons selesai"
            ),
            "alert": (
                f"HIGH_ERROR_RATE bila error_rate > {s.alert_error_rate:.0%}; HIGH_LATENCY_P95 "
                f"bila P95 > {s.alert_p95_ms:g} ms; keduanya hanya dinilai bila request valid "
                f">= {s.alert_min_samples}"
            ),
            "insufficient_data": f"request valid di window kurang dari {s.alert_min_samples}",
            "stale": f"tidak ada request bisnis dalam {s.stale_after_seconds} detik terakhir",
        }


# --------------------------------------------------------------------------- middleware
def _incoming_request_id(scope: Scope) -> str | None:
    for key, value in scope.get("headers", []):
        if key == b"x-request-id":
            candidate = value.decode("latin-1").strip()
            return candidate if _REQUEST_ID_RE.match(candidate) else None
    return None


def _route_template(scope: Scope) -> str:
    """Pakai pola route (mis. /api/orders/{order_id}) agar metrik tidak pecah per ID."""
    path = getattr(scope.get("route"), "path", None)
    if path:
        return path
    if scope.get("path", "").startswith("/static"):
        return "/static"
    return "unmatched"


class ObservabilityMiddleware:
    """Middleware ASGI: request ID, span root, log JSON, dan pencatatan metrik."""

    def __init__(self, app: ASGIApp, metrics: MetricsStore, fault_mode: str = "") -> None:
        self.app = app
        self.metrics = metrics
        self.fault_mode = fault_mode

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope) or uuid.uuid4().hex
        trace = RequestTrace(request_id=request_id)
        root_span = new_span_id()
        trace_token = _current_trace.set(trace)
        span_token = _current_span.set(root_span)
        state = {"started": False, "status": 500}

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                state["started"] = True
                state["status"] = message["status"]
                MutableHeaders(scope=message).append("X-Request-ID", request_id)
            await send(message)

        error: Exception | None = None
        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:
            error = exc
            if state["started"]:
                raise
            response = JSONResponse(
                {"detail": "Terjadi kesalahan internal pada server.", "request_id": request_id},
                status_code=500,
            )
            await response(scope, receive, send_with_request_id)
        finally:
            duration_ms = (time.perf_counter() - trace.started) * 1000
            status = int(state["status"])
            route = _route_template(scope)
            method = scope.get("method", "")
            trace.add_span(
                {
                    "span_id": root_span,
                    "parent_id": None,
                    "name": "http.request",
                    "start_ms": 0.0,
                    "duration_ms": round(duration_ms, 3),
                    "status": "error" if status >= 500 else "ok",
                }
            )
            self.metrics.record(
                method=method,
                route=route,
                status=status,
                duration_ms=duration_ms,
                request_id=request_id,
            )
            fields: dict[str, Any] = {
                "event": "request",
                "request_id": request_id,
                "method": method,
                "route": route,
                "path": scope.get("path", ""),
                "status": status,
                "duration_ms": round(duration_ms, 2),
                "spans": sorted(trace.spans, key=lambda item: item["start_ms"]),
            }
            if self.fault_mode and is_business_route(route):
                fields["fault_mode"] = self.fault_mode
            if error is not None:
                fields["error_type"] = type(error).__name__
            if route in QUIET_ROUTES and status < 500:
                level = logging.DEBUG
            elif status >= 500:
                level = logging.ERROR
            elif status >= 400:
                level = logging.WARNING
            else:
                level = logging.INFO
            logger.log(
                level, f"{method} {route} {status}", extra={"fields": fields}, exc_info=error
            )
            _current_span.reset(span_token)
            _current_trace.reset(trace_token)


def check_ops_token(request: Request, expected: str) -> bool:
    supplied = request.headers.get("x-ops-token") or request.query_params.get("token") or ""
    return bool(expected) and secrets.compare_digest(
        supplied.encode("utf-8"), expected.encode("utf-8")
    )
