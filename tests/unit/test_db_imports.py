"""Tests for database foundation imports."""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncEngine

from drama_engine.db.base import Base
from drama_engine.db.session import create_engine


def test_database_base_metadata_imports() -> None:
    """Declarative Base has TASK-003 domain tables registered."""

    assert "drama_samples" in Base.metadata.tables
    assert "story_projects" in Base.metadata.tables


def test_create_engine_returns_async_engine() -> None:
    """Database engine creation is configuration driven and async."""

    engine = create_engine("postgresql+asyncpg://user:pass@localhost:5432/db")

    try:
        assert isinstance(engine, AsyncEngine)
    finally:
        asyncio.run(engine.dispose())
