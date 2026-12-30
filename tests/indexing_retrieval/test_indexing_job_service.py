from datetime import datetime, timezone
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

import app.features.indexing_retrieval.indexing_job_service as service_module
from app.features.indexing_retrieval.enums import ArtifactType, IndexingJobStatus
from app.features.indexing_retrieval.models import IndexingJob
from app.features.indexing_retrieval.repository import IndexingJobRepository
from app.features.indexing_retrieval.indexing_job_service import IndexingJobService


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
ARTIFACT_ID = UUID("22222222-2222-2222-2222-222222222222")
JOB_ID = UUID("33333333-3333-3333-3333-333333333333")


def _job(**overrides) -> IndexingJob:
    values = {
        "id": JOB_ID,
        "project_id": PROJECT_ID,
        "artifact_type": ArtifactType.SOURCE_SYMBOL,
        "artifact_id": ARTIFACT_ID,
        "status": IndexingJobStatus.PENDING,
        "attempts": 0,
    }
    values.update(overrides)
    return IndexingJob(**values)


def _service() -> tuple[IndexingJobService, AsyncMock]:
    db = AsyncMock(spec=AsyncSession)
    repository = AsyncMock(spec=IndexingJobRepository)
    service = IndexingJobService(db)
    service.repository = repository
    return service, repository


@pytest.mark.asyncio
async def test_create_job_persists_pending_job():
    service, repository = _service()
    repository.create.side_effect = lambda job: job

    job = await service.create_job(
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=ARTIFACT_ID,
    )

    repository.create.assert_awaited_once_with(job)
    assert job.project_id == PROJECT_ID
    assert job.artifact_type == ArtifactType.SOURCE_SYMBOL
    assert job.artifact_id == ARTIFACT_ID
    assert job.artifact_path is None
    assert job.status == IndexingJobStatus.PENDING
    assert job.attempts == 0


@pytest.mark.asyncio
async def test_create_job_propagates_artifact_path():
    service, repository = _service()
    repository.create.side_effect = lambda job: job
    artifact_path = "raw_event.database.insights[0]"

    job = await service.create_job(
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.DATABASE_INSIGHT,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )

    repository.create.assert_awaited_once_with(job)
    assert job.artifact_path == artifact_path


@pytest.mark.asyncio
async def test_get_job_returns_none_when_missing():
    service, repository = _service()
    repository.get_by_id.return_value = None

    result = await service.get_job(JOB_ID)

    repository.get_by_id.assert_awaited_once_with(JOB_ID)
    assert result is None


@pytest.mark.asyncio
async def test_job_lifecycle_pending_to_running_to_completed(monkeypatch):
    service, repository = _service()
    repository.update.side_effect = lambda job: job
    started_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    completed_at = datetime(2026, 1, 1, 10, 5, tzinfo=timezone.utc)
    timestamps = iter([started_at, completed_at])
    monkeypatch.setattr(service_module, "utc_now", lambda: next(timestamps))
    job = _job(attempts=1, last_error="previous attempt failed")

    running = await service.mark_running(job)

    assert running is job
    assert job.status == IndexingJobStatus.RUNNING
    assert job.attempts == 2
    assert job.started_at == started_at
    assert job.last_error is None

    completed = await service.mark_completed(job)

    assert completed is job
    assert job.status == IndexingJobStatus.COMPLETED
    assert job.completed_at == completed_at
    assert repository.update.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "initial_status",
    [IndexingJobStatus.PENDING, IndexingJobStatus.RUNNING],
)
async def test_mark_failed_records_error_from_pending_or_running(initial_status):
    service, repository = _service()
    repository.update.side_effect = lambda job: job
    job = _job(status=initial_status)
    error = RuntimeError("embedding provider unavailable")

    failed = await service.mark_failed(job, error)

    repository.update.assert_awaited_once_with(job)
    assert failed is job
    assert job.status == IndexingJobStatus.FAILED
    assert job.last_error == "embedding provider unavailable"
