"""Konfigurasi aplikasi. Semua parameter dibaca dari environment variable.

Daftar lengkap parameter ada di .env.example. Nilai asli (termasuk OPS_TOKEN) disimpan
di server, tidak pernah di git.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

APP_ENVS = ("development", "test", "staging", "production", "drill")
FAULT_MODES = ("order_503",)
# Fault terkontrol (simulasi gangguan) tidak boleh aktif di production demo.
FAULT_ALLOWED_ENVS = ("development", "test", "staging", "drill")
# Environment yang wajib memakai OPS_TOKEN asli, bukan nilai bawaan atau placeholder.
TOKEN_REQUIRED_ENVS = ("staging", "production", "drill")
PLACEHOLDER_PREFIX = "ganti-"
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


class ConfigError(RuntimeError):
    """Konfigurasi tidak valid; aplikasi sengaja menolak start."""


def _version_from_file() -> str:
    try:
        return (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def _text(env: Mapping[str, str], key: str, default: str = "") -> str:
    return (env.get(key) or "").strip() or default


def _int(env: Mapping[str, str], key: str, default: int, minimum: int = 0) -> int:
    raw = _text(env, key)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} harus bilangan bulat, bukan {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{key} minimal {minimum}, bukan {value}")
    return value


def _float(env: Mapping[str, str], key: str, default: float, low: float, high: float) -> float:
    raw = _text(env, key)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} harus angka, bukan {raw!r}") from exc
    if not low < value <= high:
        raise ConfigError(f"{key} harus lebih dari {low} dan paling besar {high}, bukan {value}")
    return value


@dataclass(frozen=True)
class Settings:
    app_env: str
    app_version: str
    git_commit: str
    build_time: str
    image_ref: str
    database_path: Path
    backup_dir: Path
    ops_token: str
    fault_mode: str
    seed_demo_orders: int
    log_level: str
    metrics_window_seconds: int
    alert_min_samples: int
    alert_error_rate: float
    alert_p95_ms: float
    stale_after_seconds: int
    alert_eval_interval_seconds: int
    service_name: str = "laundry-app"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env

        app_env = _text(env, "APP_ENV", "development").lower()
        if app_env not in APP_ENVS:
            raise ConfigError(
                f"APP_ENV harus salah satu dari {', '.join(APP_ENVS)}, bukan {app_env!r}"
            )

        fault_mode = _text(env, "FAULT_MODE").lower()
        if fault_mode and fault_mode not in FAULT_MODES:
            raise ConfigError(
                f"FAULT_MODE tidak dikenal: {fault_mode!r} (pilihan: kosong atau order_503)"
            )
        if fault_mode and app_env not in FAULT_ALLOWED_ENVS:
            raise ConfigError(
                f"FAULT_MODE hanya boleh aktif di {', '.join(FAULT_ALLOWED_ENVS)}; APP_ENV={app_env}"
            )

        ops_token = _text(env, "OPS_TOKEN")
        if app_env in TOKEN_REQUIRED_ENVS:
            if not ops_token or ops_token.startswith(PLACEHOLDER_PREFIX):
                raise ConfigError(f"OPS_TOKEN wajib diisi nilai asli untuk APP_ENV={app_env}")
        elif not ops_token:
            ops_token = "dev-token"

        log_level = _text(env, "LOG_LEVEL", "INFO").upper()
        if log_level not in LOG_LEVELS:
            raise ConfigError(f"LOG_LEVEL harus salah satu dari {', '.join(LOG_LEVELS)}")

        return cls(
            app_env=app_env,
            app_version=_text(env, "APP_VERSION") or _version_from_file(),
            git_commit=_text(env, "GIT_COMMIT", "unknown"),
            build_time=_text(env, "BUILD_TIME", "unknown"),
            image_ref=_text(env, "APP_IMAGE", "local"),
            database_path=Path(_text(env, "DATABASE_PATH", "data/laundry.db")),
            backup_dir=Path(_text(env, "BACKUP_DIR", "backups")),
            ops_token=ops_token,
            fault_mode=fault_mode,
            seed_demo_orders=_int(env, "SEED_DEMO_ORDERS", 8),
            log_level=log_level,
            metrics_window_seconds=_int(env, "METRICS_WINDOW_SECONDS", 300, minimum=10),
            alert_min_samples=_int(env, "ALERT_MIN_SAMPLES", 10, minimum=1),
            alert_error_rate=_float(env, "ALERT_ERROR_RATE", 0.05, low=0.0, high=1.0),
            alert_p95_ms=_float(env, "ALERT_P95_MS", 500.0, low=0.0, high=600_000.0),
            stale_after_seconds=_int(env, "STALE_AFTER_SECONDS", 120, minimum=5),
            alert_eval_interval_seconds=_int(env, "ALERT_EVAL_INTERVAL_SECONDS", 5),
        )
