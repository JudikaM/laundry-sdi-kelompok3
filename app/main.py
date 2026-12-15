"""Aplikasi web Pencatatan Laundry - Final Project SDI Kelompok 3.

Layar inti : Buat Order (/orders/new), Daftar Order (/orders), Ringkasan (/summary)
API JSON   : /api/layanan, /api/orders, /api/orders/{id}, /api/orders/{id}/status, /api/summary
Operasional: /health, /ready, /version, /metrics, /dashboard
"""

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app import db, repository, services
from app.config import Settings
from app.domain import (
    STATUSES,
    BusinessRuleError,
    DomainError,
    InvalidInputError,
    NotFoundError,
    SimulatedFaultError,
    next_status,
)
from app.formatting import ENV_LABELS, kg, rupiah, wib
from app.observability import (
    MetricsStore,
    ObservabilityMiddleware,
    check_ops_token,
    current_request_id,
    log_event,
    setup_logging,
)
from app.schemas import OrderCreate, StatusOrder, StatusUpdate

BASE_DIR = Path(__file__).resolve().parent

ERROR_STATUS: dict[type[DomainError], int] = {
    InvalidInputError: 422,
    NotFoundError: 404,
    BusinessRuleError: 409,
    SimulatedFaultError: 503,
}

FIELD_MESSAGES = {
    "nama_pelanggan": "Nama pelanggan wajib diisi (maksimal 100 karakter).",
    "layanan_kode": "Pilih salah satu layanan.",
    "berat_kg": "Berat harus angka lebih dari 0 sampai 50 kg, maksimal 1 angka di belakang koma.",
}


def friendly_errors(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for error in exc.errors():
        field = str(error["loc"][0]) if error.get("loc") else ""
        message = FIELD_MESSAGES.get(field, error.get("msg", "Input tidak valid."))
        if message not in messages:
            messages.append(message)
    return messages


def field_errors(exc: ValidationError) -> dict[str, str]:
    """Pesan per kolom, ditampilkan tepat di bawah kolom yang salah."""
    errors: dict[str, str] = {}
    for error in exc.errors():
        field = str(error["loc"][0]) if error.get("loc") else ""
        if field in FIELD_MESSAGES:
            errors.setdefault(field, FIELD_MESSAGES[field])
    return errors


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    """Satu koneksi SQLite per request, ditutup setelah respons dikirim."""
    conn = db.connect(request.app.state.settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]


async def alert_loop(metrics: MetricsStore, interval: int) -> None:
    """Evaluasi alert berkala agar perubahan status tercatat di log walau dashboard tertutup."""
    while True:
        await asyncio.sleep(interval)
        metrics.evaluate()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    setup_logging(settings)
    metrics = MetricsStore(settings)
    started_at = db.utc_now()

    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    templates.env.filters.update(rupiah=rupiah, kg=kg, wib=wib)
    templates.env.globals.update(
        settings=settings,
        request_id=current_request_id,
        next_status=next_status,
        env_label=ENV_LABELS.get(settings.app_env, settings.app_env.upper()),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db.init_db(settings.database_path, seed_demo_orders=settings.seed_demo_orders)
        log_event(
            logging.INFO,
            "startup",
            event="startup",
            commit=settings.git_commit,
            image=settings.image_ref,
            fault_mode=settings.fault_mode or None,
            database=str(settings.database_path),
        )
        task = None
        if settings.alert_eval_interval_seconds > 0:
            task = asyncio.create_task(alert_loop(metrics, settings.alert_eval_interval_seconds))
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            log_event(logging.INFO, "shutdown", event="shutdown")

    app = FastAPI(
        title="Laundry Kelompok 3",
        version=settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.metrics = metrics
    app.add_middleware(ObservabilityMiddleware, metrics=metrics, fault_mode=settings.fault_mode)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    def render(
        request: Request,
        template: str,
        context: dict | None = None,
        *,
        status_code: int = 200,
        active: str | None = None,
    ):
        return templates.TemplateResponse(
            request, template, {"active": active, **(context or {})}, status_code=status_code
        )

    @app.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        body: dict = {"detail": str(exc), "request_id": current_request_id()}
        if isinstance(exc, SimulatedFaultError):
            body["simulasi"] = True
        return JSONResponse(body, status_code=ERROR_STATUS.get(type(exc), 400))

    # ------------------------------------------------------------------ operasional
    @app.get("/health", tags=["operasional"])
    async def health():
        """Proses aplikasi hidup."""
        return {"status": "ok"}

    @app.get("/ready", tags=["operasional"])
    def ready():
        """Dependensi penting (database + seed layanan) siap dipakai."""
        ok, checks = db.check_ready(settings.database_path)
        return JSONResponse(
            {"status": "ready" if ok else "not_ready", "checks": checks},
            status_code=200 if ok else 503,
        )

    @app.get("/version", tags=["operasional"])
    async def version():
        """Identitas rilis yang sedang berjalan."""
        return {
            "service": settings.service_name,
            "version": settings.app_version,
            "commit": settings.git_commit,
            "build_time": settings.build_time,
            "image": settings.image_ref,
            "env": settings.app_env,
            "fault_mode": settings.fault_mode or None,
            "started_at": started_at,
        }

    @app.get("/metrics", tags=["operasional"])
    def metrics_endpoint(request: Request):
        """Metrik window + status alert. Butuh header X-Ops-Token."""
        if not check_ops_token(request, settings.ops_token):
            return JSONResponse(
                {"detail": "Butuh header X-Ops-Token (atau ?token=) yang benar."}, status_code=401
            )
        return metrics.evaluate()

    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard(request: Request):
        if not check_ops_token(request, settings.ops_token):
            context = {
                "title": "Butuh token monitoring",
                "message": "Dashboard dan /metrics hanya bisa dibuka dengan OPS_TOKEN milik "
                "environment ini. Token tidak ada di URL atau tidak cocok.",
                "kode": 401,
            }
            # Perintah ops.py hanya ada untuk environment server (staging/production/drill).
            if settings.app_env in ("staging", "production", "drill"):
                context["hint"] = "Cetak URL lengkap dari laptop kelompok, lalu buka hasilnya:"
                context["hint_code"] = f"python scripts/ops.py dashboard {settings.app_env}"
            return render(request, "error.html", context, status_code=401)
        return templates.TemplateResponse(
            request, "dashboard.html", {"token": request.query_params.get("token", "")}
        )

    # ------------------------------------------------------------------ API JSON
    @app.get("/api/layanan", tags=["api"])
    def api_layanan(conn: Conn):
        return repository.list_layanan(conn)

    @app.post("/api/orders", status_code=201, tags=["api"])
    def api_create_order(payload: OrderCreate, conn: Conn):
        return services.create_order(conn, payload, settings)

    @app.get("/api/orders", tags=["api"])
    def api_list_orders(conn: Conn, status: StatusOrder | None = None):
        """100 order terbaru; ?status=diterima|diproses|selesai untuk filter (v1.1.0)."""
        return services.list_orders(conn, status)

    @app.get("/api/orders/{order_id}", tags=["api"])
    def api_get_order(order_id: int, conn: Conn):
        return services.get_order(conn, order_id)

    @app.patch("/api/orders/{order_id}/status", tags=["api"])
    def api_change_status(order_id: int, payload: StatusUpdate, conn: Conn):
        return services.change_status(conn, order_id, payload.status)

    @app.get("/api/summary", tags=["api"])
    def api_summary(conn: Conn):
        return services.summary(conn)

    # ------------------------------------------------------------------ halaman HTML
    def orders_page(
        request: Request,
        conn: sqlite3.Connection,
        *,
        created: int | None = None,
        updated: int | None = None,
        error: str | None = None,
        status_filter: str | None = None,
        status_code: int = 200,
    ):
        context = {
            "orders": services.list_orders(conn, status_filter),
            "summary": services.summary(conn),
            "status_filter": status_filter,
            "created": created,
            "updated": updated,
            "error": error,
        }
        return render(request, "orders.html", context, status_code=status_code, active="orders")

    @app.get("/", include_in_schema=False)
    def index():
        return RedirectResponse("/orders", status_code=303)

    @app.get("/orders/new", response_class=HTMLResponse, include_in_schema=False)
    def page_new_order(request: Request, conn: Conn):
        context = {
            "layanan": repository.list_layanan(conn),
            "form": {},
            "errors": [],
            "field_errors": {},
        }
        return render(request, "order_new.html", context, active="new")

    @app.post("/orders", response_class=HTMLResponse, include_in_schema=False)
    def page_create_order(
        request: Request,
        conn: Conn,
        nama_pelanggan: Annotated[str, Form()] = "",
        layanan_kode: Annotated[str, Form()] = "",
        berat_kg: Annotated[str, Form()] = "",
    ):
        form = {
            "nama_pelanggan": nama_pelanggan,
            "layanan_kode": layanan_kode,
            "berat_kg": berat_kg.replace(",", ".").strip(),
        }
        context = {"layanan": repository.list_layanan(conn), "form": form}
        try:
            order = services.create_order(conn, OrderCreate.model_validate(form), settings)
        except ValidationError as exc:
            context["errors"] = friendly_errors(exc)
            context["field_errors"] = field_errors(exc)
            return render(request, "order_new.html", context, status_code=422, active="new")
        except InvalidInputError as exc:
            context["errors"] = [str(exc)]
            context["field_errors"] = {"layanan_kode": str(exc)}
            return render(request, "order_new.html", context, status_code=422, active="new")
        except SimulatedFaultError as exc:
            # Isian pengguna disimpan supaya bisa dikirim ulang tanpa mengetik lagi.
            nama_layanan = {item["kode"]: item["nama"] for item in context["layanan"]}
            context = {
                "retry_layanan": nama_layanan.get(layanan_kode, layanan_kode),
                "title": "Order belum tersimpan",
                "message": str(exc),
                "hint": "Isian kamu masih tersimpan di halaman ini. Coba simpan lagi setelah "
                "gangguan selesai.",
                "simulasi": True,
                "kode": 503,
                "retry_form": form,
            }
            return render(request, "error.html", context, status_code=503)
        return RedirectResponse(f"/orders?created={order['id']}", status_code=303)

    @app.get("/orders", response_class=HTMLResponse, include_in_schema=False)
    def page_orders(
        request: Request,
        conn: Conn,
        created: int | None = None,
        updated: int | None = None,
        status: str | None = None,
    ):
        if status and status not in STATUSES:
            return orders_page(
                request, conn, error=f"Filter status '{status}' tidak dikenal.", status_code=422
            )
        return orders_page(
            request, conn, created=created, updated=updated, status_filter=status or None
        )

    @app.post("/orders/{order_id}/status", response_class=HTMLResponse, include_in_schema=False)
    def page_change_status(
        request: Request,
        order_id: int,
        conn: Conn,
        status: Annotated[str, Form()] = "",
        filter_status: Annotated[str, Form()] = "",
    ):
        # Setelah mengubah status, kembali ke daftar dengan filter yang sama.
        back = filter_status if filter_status in STATUSES else None
        try:
            target = StatusUpdate.model_validate({"status": status}).status
            services.change_status(conn, order_id, target)
        except ValidationError:
            return orders_page(
                request,
                conn,
                error=f"Status '{status}' tidak dikenal.",
                status_filter=back,
                status_code=422,
            )
        except NotFoundError as exc:
            return orders_page(request, conn, error=str(exc), status_filter=back, status_code=404)
        except BusinessRuleError as exc:
            return orders_page(request, conn, error=str(exc), status_filter=back, status_code=409)
        suffix = f"&status={back}" if back else ""
        return RedirectResponse(f"/orders?updated={order_id}{suffix}", status_code=303)

    @app.get("/summary", response_class=HTMLResponse, include_in_schema=False)
    def page_summary(request: Request, conn: Conn):
        return render(
            request, "summary.html", {"summary": services.summary(conn)}, active="summary"
        )

    return app
