"""Database engine, session factory and initialisation helpers."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Declarative base shared by every model."""


def _engine_kwargs(database_url: str) -> dict:
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        # Ensure the parent directory exists for file-backed SQLite databases.
        if database_url.startswith("sqlite:///"):
            raw_path = database_url.removeprefix("sqlite:///")
            if raw_path and raw_path != ":memory:":
                Path(raw_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
    return kwargs


engine = create_engine(settings.database_url, **_engine_kwargs(settings.database_url))
SessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
)


def init_db(reset: bool = False) -> None:
    """Create all tables and seed the verification registry.

    ``reset=True`` is intended for tests and explicit local resets only.
    """

    # Importing models registers them with Base.metadata.
    from app import models  # noqa: F401
    from app.verification.registry import seed_registry

    if reset:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        seed_registry(db)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a short-lived SQLAlchemy session."""

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
