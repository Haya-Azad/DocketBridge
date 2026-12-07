"""AWS Lambda entry point for the FastAPI application.

``Mangum`` translates API Gateway events into ASGI calls.  The SQLite default
is only suitable for local development; production guidance in the README
explains why a managed database and a mounted secrets strategy are required.
"""

from __future__ import annotations

from mangum import Mangum

from app.database import init_db
from app.main import app

init_db()

handler = Mangum(app, lifespan="off")
