"""Skema input API. Pydantic memvalidasi input; input tidak valid dijawab HTTP 422."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

StatusOrder = Literal["diterima", "diproses", "selesai"]


class OrderCreate(BaseModel):
    """Input pembuatan order. Total harga sengaja tidak diterima dari klien (dihitung server)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    nama_pelanggan: Annotated[str, Field(min_length=1, max_length=100)]
    layanan_kode: Annotated[str, Field(min_length=1, max_length=10)]
    berat_kg: Annotated[Decimal, Field(gt=0, le=50, decimal_places=1)]


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: StatusOrder
