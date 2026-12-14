"""Aturan bisnis murni (tanpa database) supaya mudah dites dan dijelaskan."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

STATUS_DITERIMA = "diterima"
STATUS_DIPROSES = "diproses"
STATUS_SELESAI = "selesai"
STATUSES = (STATUS_DITERIMA, STATUS_DIPROSES, STATUS_SELESAI)

# Aturan bisnis utama: status hanya boleh maju satu langkah.
#   diterima -> diproses -> selesai
# Tidak boleh mundur, tidak boleh melompat, dan "selesai" adalah status akhir.
NEXT_STATUS = {STATUS_DITERIMA: STATUS_DIPROSES, STATUS_DIPROSES: STATUS_SELESAI}


class DomainError(Exception):
    """Kesalahan bisnis yang pesannya aman ditampilkan ke pengguna."""


class InvalidInputError(DomainError):
    """Input tidak valid (HTTP 422)."""


class NotFoundError(DomainError):
    """Data tidak ditemukan (HTTP 404)."""


class BusinessRuleError(DomainError):
    """Melanggar aturan bisnis (HTTP 409)."""


class SimulatedFaultError(DomainError):
    """Gangguan SIMULASI dari FAULT_MODE, hanya untuk drill (HTTP 503)."""


def next_status(current: str) -> str | None:
    return NEXT_STATUS.get(current)


def hitung_total(berat_kg: Decimal, harga_per_kg: int) -> int:
    """Total harga = berat x harga per kg, dibulatkan ke rupiah terdekat."""
    return int((berat_kg * harga_per_kg).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def check_transition(current: str, target: str) -> None:
    """Tolak perubahan status yang melanggar alur diterima -> diproses -> selesai."""
    expected = NEXT_STATUS.get(current)
    if expected is None:
        raise BusinessRuleError(
            f"Order berstatus '{current}' sudah final dan tidak bisa diubah lagi."
        )
    if target != expected:
        raise BusinessRuleError(
            f"Status '{current}' hanya bisa diubah ke '{expected}', bukan '{target}'. "
            "Alur yang diizinkan: diterima -> diproses -> selesai."
        )
