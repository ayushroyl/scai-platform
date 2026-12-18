"""Shared pytest teardown hooks to prevent Windows SQLite file-lock errors."""

from __future__ import annotations

import pytest


@pytest.fixture(scope="session", autouse=True)
def dispose_global_engine_on_exit():
    yield
    try:
        from app.db.database import engine

        engine.dispose()
    except Exception:
        pass
