"""kilnfire ASGI entry: FastAPI + static Vue."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import auth, db
from backend.audit_svc import router as audit_router
from backend.cart_svc import router as cart_router
from backend.curve_svc import router as curve_router
from backend.firing_svc import router as firing_router
from backend.glaze_svc import router as glaze_router
from backend.inspect_svc import router as inspect_router
from backend.kiln_svc import router as kiln_router
from backend.locks_svc import router as locks_router
from backend.stubs_humidity import router as humidity_router
from backend.stubs_thermo import router as thermo_router
from backend.warehouse_svc import router as warehouse_router
from backend.reports_svc import router as reports_router
from backend.catalog_svc import router as catalog_router
from backend.schedule_svc import router as schedule_router
from backend.handbook_svc import router as handbook_router
from backend.loading_svc import router as loading_router
from backend.qc_svc import router as qc_router
from backend.calc_svc import router as calc_router

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"


class LoginIn(BaseModel):
    username: str
    password: str


def create_app() -> FastAPI:
    app = FastAPI(title="kilnfire 陶瓷窑炉烧成台账", version="1.0.0")

    @app.on_event("startup")
    def _startup() -> None:
        conn = db.connect()
        try:
            db.init_schema(conn)
            auth.ensure_users(conn)
            seed_if_empty(conn)
            conn.commit()
        finally:
            conn.close()

    @app.post("/api/login")
    def api_login(payload: LoginIn):
        return auth.login(payload.username, payload.password)

    @app.get("/api/me")
    def api_me(user=Depends(auth.current_user)):
        return user

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "kilnfire"}

    app.include_router(kiln_router)
    app.include_router(cart_router)
    app.include_router(glaze_router)
    app.include_router(firing_router)
    app.include_router(curve_router)
    app.include_router(inspect_router)
    app.include_router(warehouse_router)
    app.include_router(reports_router)
    app.include_router(catalog_router)
    app.include_router(schedule_router)
    app.include_router(handbook_router)
    app.include_router(loading_router)
    app.include_router(qc_router)
    app.include_router(calc_router)
    app.include_router(locks_router)
    app.include_router(audit_router)
    app.include_router(thermo_router)
    app.include_router(humidity_router)

    app.mount("/assets", StaticFiles(directory=str(FRONTEND)), name="assets")

    @app.get("/")
    def index():
        return FileResponse(FRONTEND / "index.html")

    return app


def seed_if_empty(conn) -> None:
    n = db.one(conn, "SELECT COUNT(*) AS c FROM kilns")
    if n and n["c"] > 0:
        return
    seed_path = ROOT / "fixtures" / "seed.json"
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    for k in data.get("kilns", []):
        conn.execute(
            "INSERT INTO kilns(code, name, max_temp_c, status) VALUES (?,?,?,?)",
            (k["code"], k["name"], k["max_temp_c"], k.get("status", "idle")),
        )
    for c in data.get("carts", []):
        conn.execute(
            "INSERT INTO carts(code, shelf_tiers, status) VALUES (?,?,?)",
            (c["code"], c["shelf_tiers"], c.get("status", "idle")),
        )
    for g in data.get("glazes", []):
        conn.execute(
            "INSERT INTO glaze_batches(batch_no, formula, status, note) VALUES (?,?,?,?)",
            (g["batch_no"], g["formula"], g.get("status", "open"), g.get("note", "")),
        )
    for b in data.get("bays", []):
        conn.execute(
            "INSERT INTO warehouse_slots(bay_code, capacity, used) VALUES (?,?,?)",
            (b["bay_code"], b["capacity"], b.get("used", 0)),
        )
    from backend import stubs_humidity, stubs_thermo

    stubs_thermo.ensure_row(conn)
    stubs_humidity.ensure_row(conn)
    # sample firings
    for f in data.get("firings", []):
        conn.execute(
            """
            INSERT INTO firings(kiln_id, cart_id, glaze_batch_id, run_no, state, sealed,
              sealed_at, target_peak_c, created_at, note)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            (
                f["kiln_id"],
                f["cart_id"],
                f.get("glaze_batch_id"),
                f["run_no"],
                f.get("state", "draft"),
                1 if f.get("sealed") else 0,
                f.get("sealed_at"),
                f["target_peak_c"],
                f["created_at"],
                f.get("note", ""),
            ),
        )
    for p in data.get("curve_points", []):
        conn.execute(
            "INSERT INTO curve_points(firing_id, minute_offset, temp_c, source) VALUES (?,?,?,?)",
            (p["firing_id"], p["minute_offset"], p["temp_c"], p.get("source", "manual")),
        )
    for s in data.get("seals", []):
        conn.execute(
            """
            INSERT INTO curve_seals(firing_id, seal_token, point_count, peak_c, sealed_by, sealed_at)
            VALUES (?,?,?,?,?,?)
            """,
            (
                s["firing_id"],
                s["seal_token"],
                s["point_count"],
                s["peak_c"],
                s["sealed_by"],
                s["sealed_at"],
            ),
        )


app = create_app()
