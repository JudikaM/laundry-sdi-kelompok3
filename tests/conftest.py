from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import make_settings


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    # `with` menjalankan lifespan aplikasi (membuat skema + seed layanan).
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def make_client(tmp_path):
    """Buat client dengan konfigurasi khusus, mis. make_client(app_env="staging")."""
    opened: list[TestClient] = []

    def factory(**overrides: object) -> TestClient:
        test_client = TestClient(create_app(make_settings(tmp_path, **overrides)))
        test_client.__enter__()
        opened.append(test_client)
        return test_client

    yield factory
    for test_client in opened:
        test_client.__exit__(None, None, None)
