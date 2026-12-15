"""SIMULASI drill "pipeline gagal". Tes ini SENGAJA salah dan hanya ada di branch uji.

Tujuannya membuktikan bahwa tes yang gagal menghentikan rilis: workflow Release berhenti di
gerbang tes, image tidak dibangun, dan versi production tidak berubah. Jangan di-merge ke main.
"""

from decimal import Decimal

from app.domain import hitung_total


def test_simulasi_pipeline_gagal():
    # Nilai yang benar 24000 (3 kg x Rp8.000). Angka 25000 sengaja salah untuk drill.
    assert hitung_total(Decimal("3"), 8000) == 25000
