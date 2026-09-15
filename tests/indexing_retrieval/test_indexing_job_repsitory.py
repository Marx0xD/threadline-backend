from unittest.mock import AsyncMock
import uuid
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from app.features.indexing_retrieval.enums import ArtifactType, IndexingJobStatus
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.indexing_retrieval.exceptions import IndexingJobPersistenceError
from app.features.indexing_retrieval.models import IndexingJob
from app.features.indexing_retrieval.repository import IndexingJobRepository
from app.features.threadline_project.models import ThreadlineProject


def _job(project_id: uuid.UUID, **overrides) -> IndexingJob:
    job = IndexingJob(
        id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
        project_id=project_id,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=uuid.UUID("33333333-3333-3333-3333-333333333333"),
        status=IndexingJobStatus.PENDING,
        attempts=0,
    )
    for key, value in overrides.items():
        setattr(job, key, value)
    return job


async def _create_project(db_session: AsyncSession) -> ThreadlineProject:
    project = ThreadlineProject(
        project_name="Indexing Retrieval Test",
        project_id=f"indexing-retrieval-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    return project


@pytest.mark.asyncio
async def test_create_persists_and_returns_job(db_session):
    project = await _create_project(db_session)
    repo = IndexingJobRepository(db_session)
    job = _job(project.id)
    index_job = await repo.create(job)
    persisted = await repo.get_by_id(job.id)

    assert persisted is not None
    assert persisted.id == job.id
    assert persisted.status == IndexingJobStatus.PENDING

    assert index_job.id == job.id
    assert index_job.project_id == job.project_id
    assert index_job.artifact_type == job.artifact_type
    assert index_job.artifact_id == job.artifact_id
    assert index_job.artifact_path is None
    assert index_job.status == job.status
    assert index_job.attempts == job.attempts


@pytest.mark.asyncio
async def test_create_persists_artifact_path(db_session):
    project = await _create_project(db_session)
    repo = IndexingJobRepository(db_session)
    artifact_path = "raw_event.database.summary.insights[1]"

    job = await repo.create(_job(project.id, artifact_path=artifact_path))
    persisted = await repo.get_by_id(job.id)

    assert persisted is not None
    assert persisted.artifact_path == artifact_path


@pytest.mark.asyncio
async def test_get_by_id_returns_none_for_missing_job(db_session):
    repo = IndexingJobRepository(db_session)

    assert await repo.get_by_id(uuid4()) is None


@pytest.mark.asyncio
async def test_get_by_artifact_returns_only_matches_newest_first(db_session):
    project = await _create_project(db_session)
    other_project = await _create_project(db_session)
    repo = IndexingJobRepository(db_session)
    artifact_id = uuid.UUID("33333333-3333-3333-3333-333333333333")
    created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    older = await repo.create(
        _job(
            project.id,
            id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
            artifact_id=artifact_id,
            created_at=created_at,
        )
    )
    newer = await repo.create(
        _job(
            project.id,
            id=uuid.UUID("22222222-2222-2222-2222-222222222222"),
            artifact_id=artifact_id,
            created_at=created_at + timedelta(minutes=1),
        )
    )
    await repo.create(
        _job(
            project.id,
            id=uuid.UUID("44444444-4444-4444-4444-444444444444"),
            artifact_id=uuid4(),
            created_at=created_at + timedelta(minutes=2),
        )
    )
    await repo.create(
        _job(
            project.id,
            id=uuid.UUID("55555555-5555-5555-5555-555555555555"),
            artifact_type=ArtifactType.SOURCE_ROUTE,
            artifact_id=artifact_id,
            created_at=created_at + timedelta(minutes=3),
        )
    )
    await repo.create(
        _job(
            other_project.id,
            id=uuid.UUID("66666666-6666-6666-6666-666666666666"),
            artifact_id=artifact_id,
            created_at=created_at + timedelta(minutes=4),
        )
    )

    jobs = await repo.get_by_artifact(
        project.id,
        ArtifactType.SOURCE_SYMBOL,
        artifact_id,
    )

    assert [job.id for job in jobs] == [newer.id, older.id]


@pytest.mark.asyncio
async def test_get_by_status_filters_limits_and_orders_oldest_first(db_session):
    project = await _create_project(db_session)
    repo = IndexingJobRepository(db_session)
    created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    oldest = await repo.create(
        _job(
            project.id,
            id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
            created_at=created_at,
        )
    )
    await repo.create(
        _job(
            project.id,
            id=uuid.UUID("22222222-2222-2222-2222-222222222222"),
            status=IndexingJobStatus.FAILED,
            created_at=created_at + timedelta(minutes=1),
        )
    )
    second_oldest = await repo.create(
        _job(
            project.id,
            id=uuid.UUID("33333333-3333-3333-3333-333333333333"),
            created_at=created_at + timedelta(minutes=2),
        )
    )
    await repo.create(
        _job(
            project.id,
            id=uuid.UUID("44444444-4444-4444-4444-444444444444"),
            created_at=created_at + timedelta(minutes=3),
        )
    )

    jobs = await repo.get_by_status(IndexingJobStatus.PENDING, limit=2)

    assert [job.id for job in jobs] == [oldest.id, second_oldest.id]


@pytest.mark.asyncio
async def test_update_persists_job_state_changes(db_session):
    project = await _create_project(db_session)
    repo = IndexingJobRepository(db_session)
    job = await repo.create(_job(project.id))
    started_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    completed_at = datetime(2026, 1, 1, 10, 5, tzinfo=timezone.utc)
    job.status = IndexingJobStatus.FAILED
    job.attempts = 2
    job.last_error = "embedding provider unavailable"
    job.started_at = started_at
    job.completed_at = completed_at

    updated = await repo.update(job)
    job_id = job.id
    db_session.expunge(job)
    persisted = await repo.get_by_id(job_id)

    assert updated is job
    assert persisted is not None
    assert persisted.status == IndexingJobStatus.FAILED
    assert persisted.attempts == 2
    assert persisted.last_error == "embedding provider unavailable"
    assert persisted.started_at == started_at
    assert persisted.completed_at == completed_at


@pytest.mark.asyncio
async def test_delete_removes_job(db_session):
    project = await _create_project(db_session)
    repo = IndexingJobRepository(db_session)
    job = await repo.create(_job(project.id))
    job_id = job.id

    await repo.delete(job)

    assert await repo.get_by_id(job_id) is None


@pytest.mark.asyncio
async def test_get_by_status_translates_database_failure_to_persistence_error():
    db = AsyncMock(spec=AsyncSession)
    db.execute.side_effect = SQLAlchemyError("database unavailable")
    repo = IndexingJobRepository(db)

    with pytest.raises(IndexingJobPersistenceError) as exc_info:
        await repo.get_by_status(IndexingJobStatus.PENDING)

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)
    
