import os
from pathlib import Path

import pytest_asyncio
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database.base import Base
from app.database.model_registry import import_all_models
from app.features.flow_reconstruction.models import ReconstructedFlowCase  # noqa: F401
from app.features.ingestion.models import RawRuntimeEvent  # noqa: F401
from app.features.threadline_project.models import (  # noqa: F401
    ThreadlineIngestionKey,
    ThreadlineProject,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env.test", override=False)

import_all_models()

TEST_DATABASE_URL = os.getenv("THREADLINE_BACKEND_TEST_DATABASE_URL")
TEST_SCHEMA = "threadline_test_suite"

if not TEST_DATABASE_URL:
    raise RuntimeError("THREADLINE_BACKEND_TEST_DATABASE_URL is not set")

test_database_name = make_url(TEST_DATABASE_URL).database
if not test_database_name or "test" not in test_database_name.lower():
    raise RuntimeError(
        "Refusing to reset a database whose name does not contain 'test'"
    )


@pytest_asyncio.fixture()
async def test_engine():
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        future=True,
        poolclass=NullPool,
        connect_args={
            "server_settings": {
                "search_path": f"{TEST_SCHEMA},public,extensions",
            }
        },
    )

    async with engine.begin() as conn:
        # Reset only the suite-owned schema. PostgreSQL extensions commonly live
        # in `public`; dropping that schema also drops pgvector and requires a
        # superuser to restore it.
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE"))
        await conn.execute(text(f"CREATE SCHEMA {TEST_SCHEMA}"))
        await conn.execute(
            text(f"SET search_path TO {TEST_SCHEMA}, public, extensions")
        )
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    await engine.dispose()


@pytest_asyncio.fixture()
async def db_session(test_engine):
    async_session = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session() as session:
        yield session
        await session.rollback()
