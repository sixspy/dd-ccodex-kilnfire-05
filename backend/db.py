"""SQLite helpers for kilnfire.

Schema init, row helpers, and audit insert live here.

kilnfire-05 落表裁定（甲路径，单一正式写口）：
- ``inspect_lots.aligned_seal_id``：检选版本所对齐的封存代次（curve_seals.id）；
- ``warehouse_puts.seal_id``：正式入仓行携带的封存代次外键，与
  ``inspect_lot_id``（检选版本）构成双外键；
- 双外键不齐或代次错位时，货位写口在同一事务内拒绝，warehouse_puts 零行、
  warehouse_slots.used 零增（核对逻辑见 backend/warehouse_svc.py）。
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "kilnfire.db"


def db_path() -> Path:
    env = os.environ.get("KILNFIRE_DB")
    return Path(env) if env else DEFAULT_DB


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    # 并发争用下写锁等待而非立即 database is locked（kilnfire-05 并发段）
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _migrate_columns(c: sqlite3.Connection) -> None:
    """对既有库幂等补列（CREATE TABLE IF NOT EXISTS 不会改已存在的表）。"""
    wanted: dict[str, list[tuple[str, str]]] = {
        "inspect_lots": [
            ("aligned_seal_id", "INTEGER REFERENCES curve_seals(id)"),
        ],
        "warehouse_puts": [
            ("seal_id", "INTEGER REFERENCES curve_seals(id)"),
        ],
    }
    for table, columns in wanted.items():
        existing = {row[1] for row in c.execute(f"PRAGMA table_info({table})")}
        for name, decl in columns:
            if name not in existing:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def init_schema(conn: sqlite3.Connection | None = None) -> None:
    own = conn is None
    c = connect() if own else conn
    assert c is not None
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY,
          username TEXT UNIQUE NOT NULL,
          display_name TEXT NOT NULL,
          role TEXT NOT NULL,
          password TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS kilns (
          id INTEGER PRIMARY KEY,
          code TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL,
          max_temp_c REAL NOT NULL,
          status TEXT NOT NULL DEFAULT 'idle'
        );
        CREATE TABLE IF NOT EXISTS carts (
          id INTEGER PRIMARY KEY,
          code TEXT UNIQUE NOT NULL,
          shelf_tiers INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'idle'
        );
        CREATE TABLE IF NOT EXISTS glaze_batches (
          id INTEGER PRIMARY KEY,
          batch_no TEXT UNIQUE NOT NULL,
          formula TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'open',
          note TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS firings (
          id INTEGER PRIMARY KEY,
          kiln_id INTEGER NOT NULL REFERENCES kilns(id),
          cart_id INTEGER NOT NULL REFERENCES carts(id),
          glaze_batch_id INTEGER REFERENCES glaze_batches(id),
          run_no TEXT UNIQUE NOT NULL,
          state TEXT NOT NULL DEFAULT 'draft',
          sealed INTEGER NOT NULL DEFAULT 0,
          sealed_at TEXT,
          target_peak_c REAL NOT NULL,
          created_at TEXT NOT NULL,
          note TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS curve_points (
          id INTEGER PRIMARY KEY,
          firing_id INTEGER NOT NULL REFERENCES firings(id),
          minute_offset INTEGER NOT NULL,
          temp_c REAL NOT NULL,
          source TEXT NOT NULL DEFAULT 'manual',
          UNIQUE(firing_id, minute_offset)
        );
        CREATE TABLE IF NOT EXISTS curve_seals (
          id INTEGER PRIMARY KEY,
          firing_id INTEGER UNIQUE NOT NULL REFERENCES firings(id),
          seal_token TEXT NOT NULL,
          point_count INTEGER NOT NULL,
          peak_c REAL NOT NULL,
          sealed_by TEXT NOT NULL,
          sealed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inspect_lots (
          id INTEGER PRIMARY KEY,
          firing_id INTEGER NOT NULL REFERENCES firings(id),
          grade TEXT NOT NULL,
          qty INTEGER NOT NULL,
          aligned_seal INTEGER NOT NULL DEFAULT 0,
          aligned_seal_id INTEGER REFERENCES curve_seals(id),
          created_at TEXT NOT NULL,
          operator TEXT NOT NULL,
          note TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS warehouse_slots (
          id INTEGER PRIMARY KEY,
          bay_code TEXT UNIQUE NOT NULL,
          capacity INTEGER NOT NULL,
          used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS warehouse_puts (
          id INTEGER PRIMARY KEY,
          inspect_lot_id INTEGER NOT NULL REFERENCES inspect_lots(id),
          seal_id INTEGER REFERENCES curve_seals(id),
          bay_code TEXT NOT NULL,
          qty INTEGER NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lock_holders (
          lock_key TEXT PRIMARY KEY,
          holder TEXT NOT NULL,
          generation INTEGER NOT NULL DEFAULT 1,
          expires_at TEXT
        );
        CREATE TABLE IF NOT EXISTS contention_traces (
          id INTEGER PRIMARY KEY,
          lock_key TEXT NOT NULL,
          actor TEXT NOT NULL,
          result TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_events (
          id INTEGER PRIMARY KEY,
          actor TEXT NOT NULL,
          action TEXT NOT NULL,
          entity TEXT NOT NULL,
          detail TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS stub_thermo (
          id INTEGER PRIMARY KEY CHECK (id=1),
          connected INTEGER NOT NULL DEFAULT 0,
          last_temp_c REAL,
          updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS stub_humidity (
          id INTEGER PRIMARY KEY CHECK (id=1),
          connected INTEGER NOT NULL DEFAULT 0,
          rh_pct REAL,
          updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS shadow_curve_edits (
          id INTEGER PRIMARY KEY,
          firing_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          created_at TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending'
        );
        CREATE TABLE IF NOT EXISTS shadow_inspect (
          id INTEGER PRIMARY KEY,
          firing_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          created_at TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending'
        );
        """
    )
    _migrate_columns(c)
    c.commit()
    if own:
        c.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, args)
    return [row_to_dict(r) for r in cur.fetchall()]  # type: ignore[misc]


def one(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict[str, Any] | None:
    cur = conn.execute(sql, args)
    return row_to_dict(cur.fetchone())


def audit(conn: sqlite3.Connection, actor: str, action: str, entity: str, detail: dict) -> None:
    from datetime import datetime, timezone

    conn.execute(
        "INSERT INTO audit_events(actor, action, entity, detail, created_at) VALUES (?,?,?,?,?)",
        (actor, action, entity, json.dumps(detail, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
    )
