"""Initialise the SQLite database and verification registry."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.models.endpoint import Endpoint, Evidence  # noqa: E402


def main() -> None:
    init_db()
    with SessionLocal() as db:
        endpoints = list(db.execute(select(Endpoint)).scalars().all())
        evidence = list(db.execute(select(Evidence)).scalars().all())
    print(f"Database ready: {settings.database_url}")
    print(f"Seeded endpoints: {len(endpoints)}")
    print(f"Existing evidence rows: {len(evidence)}")
    for endpoint in endpoints:
        print(f"  {endpoint.provider}.{endpoint.name}: {endpoint.status}")


if __name__ == "__main__":
    main()
