"""pytest 共享夹具：kilnfire-05 临时库 + TestClient。

与 tests/test_smoke.py 自带的 client 夹具互不干扰（本文件提供 kf_db / kf_client）。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def kf_db(tmp_path, monkeypatch):
    dbfile = tmp_path / "kf_f05.db"
    monkeypatch.setenv("KILNFIRE_DB", str(dbfile))

    from backend import auth, db
    from app import seed_if_empty

    conn = db.connect()
    db.init_schema(conn)
    auth.ensure_users(conn)
    seed_if_empty(conn)
    conn.commit()
    conn.close()
    return str(dbfile)


@pytest.fixture()
def kf_client(kf_db):
    from app import create_app

    application = create_app()
    with TestClient(application) as c:
        yield c
