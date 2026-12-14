"""Tes logika skrip operasional yang tidak butuh Docker (pemilihan target rollback, dsb.)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ops  # noqa: E402
import smoke_test  # noqa: E402


def record(id_: int, image_id: str, config: str = "cfg-baik", result: str = "ok", version="1.0.0"):
    return {
        "id": id_,
        "image_id": f"sha256:{image_id * 8}",
        "repo_digest": f"sha256:{image_id * 8}",
        "config_sha256": config,
        "result": result,
        "version": version,
        "image_ref": f"ghcr.io/contoh/laundry@sha256:{image_id * 8}",
    }


def test_rollback_ke_versi_baik_sebelumnya():
    history = [record(1, "aaaaaaaa", version="1.0.0"), record(2, "bbbbbbbb", version="1.1.0")]
    assert ops.pick_rollback_target(history)["id"] == 1


def test_rollback_melewati_deployment_identik_dengan_sekarang():
    history = [record(1, "aaaaaaaa"), record(2, "bbbbbbbb"), record(3, "bbbbbbbb")]
    assert ops.pick_rollback_target(history)["id"] == 1


def test_rollback_melewati_deployment_gagal():
    history = [record(1, "aaaaaaaa"), record(2, "bbbbbbbb", result="failed"), record(3, "cccccccc")]
    assert ops.pick_rollback_target(history)["id"] == 1


def test_rollback_konfigurasi_dengan_image_yang_sama():
    history = [
        record(1, "aaaaaaaa", config="baik"),
        record(2, "aaaaaaaa", config="fault", result="failed"),
    ]
    assert ops.pick_rollback_target(history)["id"] == 1


def test_restart_image_sama_bukan_rollback():
    history = [record(1, "aaaaaaaa"), record(2, "aaaaaaaa")]
    with pytest.raises(ops.OpsError, match="restart"):
        ops.pick_rollback_target(history)


def test_rollback_ke_tujuan_tertentu():
    history = [
        record(1, "aaaaaaaa", version="1.0.0"),
        record(2, "bbbbbbbb", version="1.1.0"),
        record(3, "cccccccc", version="1.2.0"),
    ]
    assert ops.pick_rollback_target(history, "v1.0.0")["id"] == 1
    assert ops.pick_rollback_target(history, "sha256:bbbbbbbbbb")["id"] == 2
    assert ops.pick_rollback_target(history, "#1")["id"] == 1
    with pytest.raises(ops.OpsError):
        ops.pick_rollback_target(history, "9.9.9")


def test_digest_pendek_tidak_dicocokkan():
    assert not ops.record_matches(record(1, "aaaaaaaa"), "aaa")


def test_validasi_konfigurasi_server():
    good = {"APP_ENV": "staging", "HOST_PORT": "8081", "OPS_TOKEN": "rahasia"}
    ops.validate_config("staging", good, Path("staging.env"))
    with pytest.raises(ops.OpsError, match="APP_ENV"):
        ops.validate_config("production", good, Path("x.env"))
    with pytest.raises(ops.OpsError, match="OPS_TOKEN"):
        ops.validate_config("staging", {**good, "OPS_TOKEN": "ganti-dengan-token-acak"}, Path("x"))
    with pytest.raises(ops.OpsError, match="FAULT_MODE"):
        production = {"APP_ENV": "production", "HOST_PORT": "8080", "OPS_TOKEN": "x"}
        ops.validate_config("production", {**production, "FAULT_MODE": "order_503"}, Path("x"))


def test_baca_file_env(tmp_path):
    file = tmp_path / "staging.env"
    file.write_text("# komentar\nAPP_ENV=staging\n\nOPS_TOKEN=a=b\n", encoding="utf-8")
    assert ops.read_env_file(file) == {"APP_ENV": "staging", "OPS_TOKEN": "a=b"}


def test_commit_dicocokkan_dengan_awalan():
    assert smoke_test.commit_matches("abc1234def", "abc1234")
    assert smoke_test.commit_matches("abc1234", "abc1234def")
    assert not smoke_test.commit_matches("abc1234", "abc9999")
    assert not smoke_test.commit_matches("abc", "abc")
