"""业务 LOC 粗数（排除 vendor）。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"__pycache__", ".venv", ".git", ".pytest_cache"}
EXTS = {".py", ".js", ".html", ".css"}


def main() -> None:
    total = 0
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(s in p.parts for s in SKIP):
            continue
        if p.suffix.lower() not in EXTS:
            continue
        total += len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
    print(total)


if __name__ == "__main__":
    main()
