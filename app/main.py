"""Spark Watch FastAPI application entry point, security middleware, Jinja2 pages, and WebSocket live stream."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app import __version__
from app.config import allow_iframe_embedding, get_trusted_origins
from app.database import check_database_schema, get_session_factory
from app.models import Building, Floor, Meter, Reading, Unit
from app.routers import complaints, core, custom_forecast, intelligence, operations
from app.security import ActorContext, get_authorized_meter_rows, get_workspace_mode, resolve_user_from_token
from app.services import epoch_to_iso_utc

logger = logging.getLogger("spark_watch")

APP_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ok, missing = check_database_schema()
    if not ok:
        logger.warning(
            "Database schema is incomplete (missing tables: %s). Run `python -m scripts.setup` or `alembic upgrade head`.",
            ", ".join(missing),
        )
    yield


app = FastAPI(
    title="Spark Watch",
    description="Community & Operational Resource Intelligence Platform — Monitor smarter. Detect earlier. Consume responsibly.",
    version=__version__,
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

    frame_ancestors = (
        "frame-ancestors 'self' https://*.google.com https://aistudio.google.com https://*.run.app"
        if allow_iframe_embedding()
        else "frame-ancestors 'none'"
    )
    if not allow_iframe_embedding():
        response.headers["X-Frame-Options"] = "DENY"

    # Allow Swagger UI (/docs, /openapi.json) while keeping strict CSP on app pages
    if request.url.path.startswith("/docs") or request.url.path.startswith("/redoc"):
        response.headers["Content-Security-Policy"] = f"default-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; img-src 'self' data: https://fastapi.tiangolo.com; {frame_ancestors}"
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self' ws: wss:; "
            f"object-src 'none'; base-uri 'self'; form-action 'self'; {frame_ancestors}"
        )

    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response


# Register API routers
app.include_router(core.router)
app.include_router(intelligence.router)
app.include_router(custom_forecast.router)
app.include_router(operations.router)
app.include_router(complaints.router)


def _is_trusted_ws_origin(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    if not origin:
        return True  # non-browser CLI/test clients without Origin header
    origin_clean = origin.strip().rstrip("/")
    trusted = get_trusted_origins()
    if origin_clean in trusted:
        return True
    host_hdr = websocket.headers.get("host", "").strip()
    if host_hdr:
        parsed = urlparse(origin_clean)
        if parsed.netloc == host_hdr:
            return True
    return False


def _serialize_live_reading(reading: Reading, m: Meter, u: Unit, f: Floor, b: Building) -> dict[str, Any]:
    return {
        "id": reading.id,
        "meter_id": reading.meter_id,
        "meter_code": m.code,
        "resource": m.resource,
        "unit_label": "kWh" if m.resource == "electricity" else "L",
        "building": b.name,
        "floor": f.number,
        "unit": u.name,
        "timestamp": reading.timestamp,
        "timestamp_utc": epoch_to_iso_utc(reading.timestamp),
        "value": reading.value,
        "source": reading.source,
        "scenario": reading.scenario,
    }


@app.websocket("/ws/live")
async def websocket_live_stream(websocket: WebSocket) -> None:
    if not _is_trusted_ws_origin(websocket):
        await websocket.close(code=1008, reason="Untrusted Origin")
        return

    await websocket.accept()
    try:
        init_msg = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
    except Exception:
        await websocket.close(code=1008, reason="Authentication handshake timeout")
        return

    raw_token: str | None = None
    cursor: int | None = None
    stripped = init_msg.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            raw_token = str(data.get("token", "")).strip()
            if data.get("cursor") is not None:
                cursor = int(data["cursor"])
        except Exception:
            await websocket.close(code=1008, reason="Invalid authentication JSON payload")
            return
    else:
        raw_token = stripped

    session_factory = get_session_factory()

    def _fetch_batch(current_cursor: int | None) -> tuple[bool, list[dict[str, Any]], int]:
        db = session_factory()
        try:
            user = resolve_user_from_token(db, raw_token)
            if user is None:
                return False, [], current_cursor or 0
            mode = get_workspace_mode(db, user.community_id)
            actor = ActorContext(user=user, token=raw_token or "", workspace_mode=mode)
            meter_rows = get_authorized_meter_rows(db, actor)
            if not meter_rows:
                return True, [], current_cursor or 0
            meta = {r[0].id: r for r in meter_rows}
            m_ids = list(meta.keys())

            if current_cursor is None:
                # Initial snapshot: latest 12 readings sorted ascending by id
                latest = list(
                    db.execute(
                        select(Reading)
                        .where(Reading.meter_id.in_(m_ids))
                        .order_by(Reading.id.desc())
                        .limit(12)
                    ).scalars().all()
                )
                latest.reverse()
                events = [_serialize_live_reading(r, *meta[r.meter_id]) for r in latest]
                next_cur = latest[-1].id if latest else 0
                return True, events, next_cur

            # Subsequent bounded pages: up to 200 readings with id > cursor sorted ascending
            batch = list(
                db.execute(
                    select(Reading)
                    .where(Reading.meter_id.in_(m_ids), Reading.id > current_cursor)
                    .order_by(Reading.id.asc())
                    .limit(200)
                ).scalars().all()
            )
            events = [_serialize_live_reading(r, *meta[r.meter_id]) for r in batch]
            next_cur = batch[-1].id if batch else current_cursor
            return True, events, next_cur
        finally:
            db.close()

    try:
        # Initial delivery (snapshot if cursor is None, or catch-up from provided cursor)
        valid, events, next_cursor = _fetch_batch(cursor)
        if not valid:
            await websocket.close(code=1008, reason="Unauthorized or expired session")
            return

        await websocket.send_json(
            {
                "type": "snapshot" if cursor is None else "events",
                "cursor": next_cursor,
                "events": events,
            }
        )
        cursor = next_cursor

        # Continuous scoped cursor streaming loop with session re-validation
        while True:
            # Drain any immediate follow-up pages if a large burst (>200) arrived
            valid, events, next_cursor = _fetch_batch(cursor)
            if not valid:
                await websocket.close(code=1008, reason="Session expired or revoked")
                return
            if events:
                await websocket.send_json(
                    {
                        "type": "events",
                        "cursor": next_cursor,
                        "events": events,
                    }
                )
                cursor = next_cursor
                if len(events) == 200:
                    await asyncio.sleep(0.05)
                    continue

            # Wait briefly while also listening for client ping/close
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=0.6)
                if msg.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong", "cursor": cursor})
            except asyncio.TimeoutError:
                pass
    except WebSocketDisconnect:
        return
    except Exception:
        try:
            await websocket.close(code=1011)
        except Exception:
            pass


# HTML Page Routes (Jinja2 templates served from same FastAPI server)
PAGE_ROUTES = [
    ("/login", "login.html", "Sign In", "login"),
    ("/dashboard", "dashboard.html", "Overview", "dashboard"),
    ("/analytics", "analytics.html", "Analytics & Forecasting", "analytics"),
    ("/live_monitor", "live_monitor.html", "Live Monitor", "live_monitor"),
    ("/community", "community.html", "Community Assets", "community"),
    ("/meters", "meters.html", "Meters & Readings", "meters"),
    ("/alerts", "alerts.html", "Alert Centre", "alerts"),
    ("/billing", "billing.html", "Bill Simulator", "billing"),
    ("/sustainability", "sustainability.html", "Sustainability", "sustainability"),
    ("/reports", "reports.html", "Reports & Export", "reports"),
    ("/operations", "operations.html", "Operations Centre", "operations"),
    ("/complaints", "complaints.html", "Community Complaints", "complaints"),
]


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    return RedirectResponse(url="/dashboard", status_code=302)


def _register_page_route(path: str, tpl: str, title: str, active_nav: str) -> None:
    @app.get(path, response_class=HTMLResponse, include_in_schema=False)
    def render_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name=tpl,
            context={
                "page_title": title,
                "active_nav": active_nav,
                "version": __version__,
            },
        )


for _path, _tpl, _title, _nav in PAGE_ROUTES:
    _register_page_route(_path, _tpl, _title, _nav)
