"""Simple session auth for kilnfire demo."""
from __future__ import annotations

from fastapi import Header, HTTPException

from backend import db

DEMO_USERS = {
    "chief": {"password": "kiln-demo", "role": "chief", "display_name": "窑长"},
    "firer": {"password": "kiln-demo", "role": "firer", "display_name": "司炉"},
    "inspector": {"password": "kiln-demo", "role": "inspector", "display_name": "检选员"},
}


def ensure_users(conn) -> None:
    for username, meta in DEMO_USERS.items():
        exists = db.one(conn, "SELECT id FROM users WHERE username=?", (username,))
        if not exists:
            conn.execute(
                "INSERT INTO users(username, display_name, role, password) VALUES (?,?,?,?)",
                (username, meta["display_name"], meta["role"], meta["password"]),
            )


def login(username: str, password: str) -> dict:
    meta = DEMO_USERS.get(username)
    if not meta or meta["password"] != password:
        raise HTTPException(status_code=401, detail="账密错误")
    return {
        "token": f"kiln-{username}",
        "username": username,
        "display_name": meta["display_name"],
        "role": meta["role"],
    }


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")
    token = authorization.split(" ", 1)[1].strip()
    if not token.startswith("kiln-"):
        raise HTTPException(status_code=401, detail="令牌无效")
    username = token[len("kiln-") :]
    meta = DEMO_USERS.get(username)
    if not meta:
        raise HTTPException(status_code=401, detail="用户不存在")
    return {"username": username, **meta}
