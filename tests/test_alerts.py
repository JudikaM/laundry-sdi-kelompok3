"""Tes aturan alert dan perhitungan metrik (jam dipalsukan agar hasil pasti)."""

from __future__ import annotations

from app.observability import MetricsStore, percentile_nearest_rank
from tests.helpers import make_settings


class FakeClock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def make_store(tmp_path, clock, **overrides):
    return MetricsStore(make_settings(tmp_path, **overrides), clock=clock)


def feed(store, count, status=200, duration_ms=20.0, route="/api/orders"):
    for i in range(count):
        store.record(
            method="GET", route=route, status=status, duration_ms=duration_ms, request_id=f"r{i}"
        )


def states(snapshot):
    return {alert["rule"]: alert["state"] for alert in snapshot["alerts"]}


def test_p95_nearest_rank():
    assert percentile_nearest_rank(list(range(1, 101)), 95) == 95
    assert percentile_nearest_rank([10.0], 95) == 10.0
    assert percentile_nearest_rank([5, 1, 3, 2, 4], 95) == 5
    assert percentile_nearest_rank([], 95) is None


def test_tanpa_request_statusnya_stale(tmp_path):
    store = make_store(tmp_path, FakeClock())
    assert store.evaluate()["status"] == "STALE"


def test_sampel_sedikit_statusnya_data_tidak_cukup(tmp_path):
    store = make_store(tmp_path, FakeClock())
    feed(store, 3)
    snapshot = store.evaluate()
    assert snapshot["status"] == "INSUFFICIENT_DATA"
    assert states(snapshot)["HIGH_ERROR_RATE"] == "INSUFFICIENT_DATA"


def test_error_rate_tinggi_memicu_alert(tmp_path):
    store = make_store(tmp_path, FakeClock())
    feed(store, 8)
    feed(store, 2, status=503)
    snapshot = store.evaluate()
    assert snapshot["status"] == "FIRING"
    assert states(snapshot)["HIGH_ERROR_RATE"] == "FIRING"
    assert snapshot["window"]["error_rate"] == 0.2
    assert snapshot["recent_errors"][0]["status"] == 503


def test_latency_tinggi_memicu_alert(tmp_path):
    store = make_store(tmp_path, FakeClock())
    feed(store, 10, duration_ms=800)
    assert states(store.evaluate())["HIGH_LATENCY_P95"] == "FIRING"


def test_error_4xx_tidak_memicu_alert(tmp_path):
    store = make_store(tmp_path, FakeClock())
    feed(store, 10)
    feed(store, 10, status=422)
    snapshot = store.evaluate()
    assert snapshot["status"] == "OK"
    assert snapshot["window"]["error_rate"] == 0
    assert snapshot["window"]["client_errors_4xx"] == 10


def test_route_operasional_tidak_dihitung(tmp_path):
    store = make_store(tmp_path, FakeClock())
    feed(store, 5, route="/health")
    feed(store, 5, route="/static")
    assert store.evaluate()["window"]["requests_total"] == 0


def test_data_lama_keluar_dari_window_lalu_stale(tmp_path):
    clock = FakeClock()
    store = make_store(tmp_path, clock, metrics_window_seconds=300, stale_after_seconds=120)
    feed(store, 10, status=503)
    assert store.evaluate()["status"] == "FIRING"

    clock.now += 301
    snapshot = store.evaluate()
    assert snapshot["window"]["requests_total"] == 0
    assert snapshot["status"] == "STALE"


def test_pemulihan_mengembalikan_status_ok(tmp_path):
    clock = FakeClock()
    store = make_store(tmp_path, clock, metrics_window_seconds=60)
    feed(store, 10, status=503)
    assert store.evaluate()["status"] == "FIRING"

    clock.now += 61  # gangguan keluar dari window
    feed(store, 10)
    assert store.evaluate()["status"] == "OK"
