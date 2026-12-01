from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    dbfile = tmp_path / "kilnfire_test.db"
    monkeypatch.setenv("KILNFIRE_DB", str(dbfile))

    # import after env set
    from backend import auth, db
    from app import create_app, seed_if_empty

    conn = db.connect()
    db.init_schema(conn)
    auth.ensure_users(conn)
    seed_if_empty(conn)
    conn.commit()
    conn.close()

    application = create_app()
    with TestClient(application) as c:
        yield c


def _login(client, username="chief"):
    r = client.post("/api/login", json={"username": username, "password": "kiln-demo"})
    assert r.status_code == 200
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    assert client.get("/api/health").json()["ok"] is True


def test_seed_kilns(client):
    h = _login(client)
    items = client.get("/api/kilns", headers=h).json()["items"]
    assert len(items) >= 3


def test_cannot_start_without_stubs(client):
    h = _login(client)
    firings = client.get("/api/firings", headers=h).json()["items"]
    draft = next(x for x in firings if not x["sealed"])
    r = client.post(f"/api/firings/{draft['id']}/start", headers=h, json={})
    assert r.status_code == 409


def test_seal_blocks_point_edit(client):
    h = _login(client)
    client.post("/api/stubs/thermo", headers=h, json={"connected": True, "last_temp_c": 800})
    client.post("/api/stubs/humidity", headers=h, json={"connected": True, "rh_pct": 40})
    body = {
        "kiln_id": 1,
        "cart_id": 3,
        "glaze_batch_id": 1,
        "run_no": "F-TEST-001",
        "target_peak_c": 1250,
    }
    fid = client.post("/api/firings", headers=h, json=body).json()["id"]
    for minute, temp in [(0, 30), (60, 500), (180, 1250)]:
        client.post(
            f"/api/curves/{fid}/points",
            headers=h,
            json={"minute_offset": minute, "temp_c": temp},
        )
    client.post("/api/locks/acquire", headers=h, json={"lock_key": "curve-seal", "ttl_seconds": 60})
    seal = client.post(f"/api/curves/{fid}/seal", headers=h, json={"lock_key": "curve-seal"})
    assert seal.status_code == 200
    blocked = client.post(
        f"/api/curves/{fid}/points",
        headers=h,
        json={"minute_offset": 200, "temp_c": 900},
    )
    assert blocked.status_code == 409


def test_inspect_requires_seal(client):
    h = _login(client)
    firings = client.get("/api/firings", headers=h).json()["items"]
    draft = next(x for x in firings if not x["sealed"])
    client.post("/api/locks/acquire", headers=h, json={"lock_key": "inspect-write", "ttl_seconds": 60})
    r = client.post(
        "/api/inspect",
        headers=h,
        json={
            "firing_id": draft["id"],
            "grade": "优等",
            "qty": 3,
            "mode": "formal",
            "lock_key": "inspect-write",
        },
    )
    assert r.status_code == 409
