"""Filter tampilan untuk template (format Indonesia)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7), "WIB")

ENV_LABELS = {
    "development": "DEVELOPMENT",
    "test": "TEST",
    "staging": "STAGING",
    "production": "PRODUCTION DEMO",
    "drill": "DRILL - SALINAN UJI",
}


def rupiah(value: float | None) -> str:
    if value is None:
        return "-"
    return "Rp" + f"{round(value):,}".replace(",", ".")


def kg(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{float(value):.1f}".replace(".", ",") + " kg"


def wib(value: str | None) -> str:
    if not value:
        return "-"
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return str(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(WIB).strftime("%d-%m-%Y %H:%M WIB")
