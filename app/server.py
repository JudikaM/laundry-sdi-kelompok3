"""Entry point container: jalankan uvicorn dengan log JSON.

Sengaja 1 worker: metrik disimpan di memori proses, dan SQLite paling aman dengan satu
proses penulis. Konfigurasi divalidasi sebelum server start; konfigurasi salah membuat
container berhenti dengan exit code 2 (mis. FAULT_MODE di production).
"""

from __future__ import annotations

import json
import os
import sys

import uvicorn

from app.config import ConfigError, Settings
from app.observability import log_config


def main() -> int:
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(
            json.dumps(
                {
                    "level": "ERROR",
                    "service": "laundry-app",
                    "event": "config_error",
                    "message": str(exc),
                }
            ),
            file=sys.stderr,
            flush=True,
        )
        return 2
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        workers=1,
        access_log=False,
        log_config=log_config(settings),
        timeout_graceful_shutdown=5,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
