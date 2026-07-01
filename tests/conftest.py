import os
from pathlib import Path

import pytest_asyncio
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database.base import Base
from app.features.flow_reconstruction.models import ReconstructedFlowCase  # noqa: F401
from app.features.ingestion.models import RawRuntimeEvent  # noqa: F401

# tests/conftest.py
from app.features.threadline_project.models import (  # noqa: F401
    ThreadlineIngestionKey,
    ThreadlineProject,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env.test")

TEST_DATABASE_URL = os.getenv("THREADLINE_BACKEND_TEST_DATABASE_URL")

if not TEST_DATABASE_URL:
    raise RuntimeError("THREADLINE_BACKEND_TEST_DATABASE_URL is not set")


@pytest_asyncio.fixture()
async def test_engine():
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        future=True,
        poolclass=NullPool,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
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
