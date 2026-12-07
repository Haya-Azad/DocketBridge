"""Logging configuration with credential redaction."""

from __future__ import annotations

import logging
import sys

from app.security.redaction import RedactionFilter

_CONFIGURED = False


def configure_logging(level: str = "INFO") -> None:
    """Configure process logging once, with a redaction filter installed."""

    global _CONFIGURED
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(numeric_level)
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(numeric_level)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s %(name)s :: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    handler.addFilter(RedactionFilter())
    root.addHandler(handler)

    # Third-party request libraries can log full URLs at DEBUG.  Keep them
    # quiet unless the operator explicitly asks for debug output.
    logging.getLogger("urllib3").setLevel(max(numeric_level, logging.WARNING))
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    _CONFIGURED = True
