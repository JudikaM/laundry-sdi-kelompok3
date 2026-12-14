"""Tes endpoint operasional, request ID, log JSON, metrik, dan konfigurasi."""

from __future__ import annotations

import json

import pytest

from app.config import ConfigError, Settings
from tests.helpers import create_order


def test_health_ready_version(client):
    assert client.get("/health").json() == {"status": "ok"}

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"

    version = client.get("/version").json()
    assert version["version"] == "9.9.9"
    assert version["commit"] == "abc1234def5678"
    assert version["image"].startswith("ghcr.io/contoh/laundry@sha256:")
    assert version["env"] == "test"


def test_request_id_dikembalikan_di_respons(client):
    generated = client.get("/api/layanan")
    supplied = client.get("/api/layanan", headers={"X-Request-ID": "uji-123"})
    unsafe = client.get("/api/layanan", headers={"X-Request-ID": "ada spasi\tdan tab"})

    assert len(generated.headers["X-Request-ID"]) == 32
    assert supplied.headers["X-Request-ID"] == "uji-123"
    assert unsafe.headers["X-Request-ID"] != "ada spasi\tdan tab"


def test_log_json_berisi_field_wajib_dan_span(client, capsys):
    capsys.readouterr()
    client.get("/api/layanan", headers={"X-Request-ID": "log-cek-1"})

    lines = [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")
    ]
    entry = next(line for line in lines if line.get("request_id") == "log-cek-1")

    for key in ("time", "service", "request_id", "route", "status", "duration_ms"):
        assert key in entry
    assert entry["route"] == "/api/layanan"
    assert entry["status"] == 200
    spans = {span["name"]: span for span in entry["spans"]}
    assert spans["db.list_layanan"]["parent_id"] == spans["http.request"]["span_id"]


def test_route_pakai_pola_bukan_id(client, capsys):
    order_id = create_order(client).json()["id"]
    capsys.readouterr()
    client.get(f"/api/orders/{order_id}", headers={"X-Request-ID": "pola-route"})

    lines = [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")
    ]
    entry = next(line for line in lines if line.get("request_id") == "pola-route")
    assert entry["route"] == "/api/orders/{order_id}"


def test_metrics_butuh_token(client):
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"X-Ops-Token": "salah"}).status_code == 401
    assert client.get("/metrics", headers={"X-Ops-Token": "token-tes"}).status_code == 200
    assert client.get("/dashboard?token=token-tes").status_code == 200


def test_metrics_memisahkan_4xx_input_dari_5xx_gangguan(make_client):
    client = make_client(app_env="staging", fault_mode="order_503", ops_token="rahasia-staging")
    for _ in range(3):
        assert client.get("/api/layanan").status_code == 200
    for _ in range(2):
        assert create_order(client, berat_kg=0).status_code == 422
    for _ in range(2):
        response = create_order(client)
        assert response.status_code == 503
        assert response.json()["simulasi"] is True

    window = client.get("/metrics", headers={"X-Ops-Token": "rahasia-staging"}).json()["window"]

    assert window["requests_total"] == 7
    assert window["client_errors_4xx"] == 2
    assert window["valid_requests"] == 5
    assert window["server_errors_5xx"] == 2
    assert window["success_rate"] == pytest.approx(3 / 5)


def test_fault_mode_ditolak_di_production():
    with pytest.raises(ConfigError, match="FAULT_MODE"):
        Settings.from_env(
            {"APP_ENV": "production", "OPS_TOKEN": "rahasia", "FAULT_MODE": "order_503"}
        )


def test_token_placeholder_ditolak_di_staging():
    with pytest.raises(ConfigError, match="OPS_TOKEN"):
        Settings.from_env({"APP_ENV": "staging", "OPS_TOKEN": "ganti-dengan-token-acak"})


def test_app_env_tidak_dikenal_ditolak():
    with pytest.raises(ConfigError, match="APP_ENV"):
        Settings.from_env({"APP_ENV": "prod"})
