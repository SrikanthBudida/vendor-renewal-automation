"""FastAPI app: vendor CRUD, renewal dashboard and a manual 'run reminders now' trigger."""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

from . import __version__, service
from .config import get_settings, setup_logging
from .db import connect
from .notifier import make_notifier

STATIC = Path(__file__).parent / "static"


class VendorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    service: str = Field(min_length=1, max_length=120)
    category: str = "Software"
    owner_name: str
    owner_email: EmailStr
    contract_value: float = Field(default=0, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    renewal_date: date
    term_months: int = Field(default=12, gt=0, le=120)
    auto_renew: bool = False
    notes: str = ""


class RenewIn(BaseModel):
    note: str = ""
    new_renewal_date: date | None = None


def create_app(db_path: str | None = None) -> FastAPI:
    s = get_settings()
    setup_logging(s.log_level)
    app = FastAPI(title="Vendor Renewal Automation", version=__version__)
    conn = connect(db_path or s.db_path)

    # One SQLite connection is shared by the worker threads that run sync endpoints.
    # Serialise requests so concurrent dashboard calls can't interleave cursor reads.
    db_lock = asyncio.Lock()

    @app.middleware("http")
    async def _serialise_db(request, call_next):
        async with db_lock:
            return await call_next(request)

    @app.exception_handler(service.RenewalError)
    async def _re(_: Request, exc: service.RenewalError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(LookupError)
    async def _nf(_: Request, exc: LookupError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "dry_run": s.dry_run, "milestones": s.milestones}

    @app.get("/api/dashboard")
    def dash() -> dict:
        return service.dashboard(conn)

    @app.get("/api/vendors")
    def vendors() -> list[dict]:
        return service.list_vendors(conn)

    @app.post("/api/vendors", status_code=201)
    def add(v: VendorIn) -> dict:
        data = v.model_dump()
        data["renewal_date"] = v.renewal_date.isoformat()
        return {"id": service.create_vendor(conn, data)}

    @app.post("/api/vendors/{vendor_id}/renew")
    def renew(vendor_id: int, body: RenewIn) -> dict:
        return {"renewal_date": service.mark_renewed(conn, vendor_id, body.note, body.new_renewal_date)}

    @app.post("/api/vendors/{vendor_id}/cancel")
    def cancel(vendor_id: int) -> dict:
        service.cancel_vendor(conn, vendor_id)
        return {"ok": True}

    @app.post("/api/reminders/run")
    def run() -> dict:
        r = service.run_reminders(conn, make_notifier(s), s)
        if r.failed and not r.sent:
            raise HTTPException(502, f"all {len(r.failed)} reminder(s) failed to send: {r.failed[0]['error']}")
        return {"checked": r.checked, "sent": r.sent, "failed": r.failed, "dry_run": s.dry_run}

    @app.get("/api/reminders")
    def log(limit: int = 50) -> list[dict]:
        return service.reminder_log(conn, limit)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
