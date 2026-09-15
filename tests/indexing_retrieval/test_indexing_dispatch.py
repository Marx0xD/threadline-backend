from unittest.mock import AsyncMock, Mock, call
from uuid import UUID

import pytest

import app.features.indexing_retrieval.indexing_dispatch as dispatch_module
from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.enums import ArtifactType, IndexingJobStatus
from app.features.indexing_retrieval.indexing_dispatch import (
    IndexingJobDispatcher,
)
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.indexing_retrieval.indexing_pipeline import IndexingPipeline
from app.features.indexing_retrieval.indexing_service import IndexingService
from app.features.indexing_retrieval.models import IndexingJob


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
ARTIFACT_ID = UUID("22222222-2222-2222-2222-222222222222")
JOB_ID = UUID("33333333-3333-3333-3333-333333333333")
DATABASE_INSIGHT_PATH = "raw_event.database.insights[0]"


def _job(
    *,
    artifact_type: ArtifactType = ArtifactType.SOURCE_SYMBOL,
    artifact_path: str | None = None,
) -> IndexingJob:
    return IndexingJob(
        id=JOB_ID,
        project_id=PROJECT_ID,
        artifact_type=artifact_type,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
        status=IndexingJobStatus.PENDING,
        attempts=0,
    )


def _dispatcher(monkeypatch):
    job_service = AsyncMock(spec=IndexingJobService)
    indexing_task = Mock()
    indexing_task.kiq = AsyncMock()
    monkeypatch.setattr(
        dispatch_module,
        "process_indexing_job",
        indexing_task,
    )
    return IndexingJobDispatcher(job_service), job_service, indexing_task


@pytest.mark.asyncio
async def test_create_and_enqueue_persists_before_dispatching_job_id(monkeypatch):
    dispatcher, job_service, indexing_task = _dispatcher(monkeypatch)
    job = _job()
    job_service.create_job.return_value = job
    tracker = Mock()
    tracker.attach_mock(job_service.create_job, "create_job")
    tracker.attach_mock(indexing_task.kiq, "kiq")

    result = await dispatcher.create_and_enqueue(
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=ARTIFACT_ID,
    )

    assert result is job
    assert tracker.mock_calls == [
        call.create_job(
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=ARTIFACT_ID,
            artifact_path=None,
        ),
        call.kiq(str(JOB_ID)),
    ]
    indexing_task.kiq.assert_awaited_once_with(str(job.id))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("artifact_type", "artifact_path"),
    [
        (ArtifactType.SOURCE_SYMBOL, None),
        (ArtifactType.DATABASE_INSIGHT, DATABASE_INSIGHT_PATH),
    ],
    ids=["top-level-artifact", "nested-artifact"],
)
async def test_create_and_enqueue_propagates_artifact_path(
    monkeypatch,
    artifact_type: ArtifactType,
    artifact_path: str | None,
):
    dispatcher, job_service, indexing_task = _dispatcher(monkeypatch)
    job = _job(
        artifact_type=artifact_type,
        artifact_path=artifact_path,
    )
    job_service.create_job.return_value = job

    await dispatcher.create_and_enqueue(
        project_id=PROJECT_ID,
        artifact_type=artifact_type,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )

    job_service.create_job.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_type=artifact_type,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )
    indexing_task.kiq.assert_awaited_once_with(str(JOB_ID))


@pytest.mark.asyncio
async def test_create_and_enqueue_does_not_enqueue_when_creation_fails(monkeypatch):
    dispatcher, job_service, indexing_task = _dispatcher(monkeypatch)
    error = RuntimeError("job creation failed")
    job_service.create_job.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await dispatcher.create_and_enqueue(
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=ARTIFACT_ID,
        )

    assert caught.value is error
    indexing_task.kiq.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_and_enqueue_propagates_enqueue_failure(monkeypatch):
    dispatcher, job_service, indexing_task = _dispatcher(monkeypatch)
    job = _job()
    error = RuntimeError("broker unavailable")
    job_service.create_job.return_value = job
    indexing_task.kiq.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await dispatcher.create_and_enqueue(
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=ARTIFACT_ID,
        )

    assert caught.value is error
    job_service.create_job.assert_awaited_once()
    indexing_task.kiq.assert_awaited_once_with(str(JOB_ID))


@pytest.mark.asyncio
async def test_create_and_enqueue_does_not_run_indexing_logic(monkeypatch):
    dispatcher, job_service, _ = _dispatcher(monkeypatch)
    job_service.create_job.return_value = _job()
    process_job = AsyncMock()
    index = AsyncMock()
    embed = Mock()
    monkeypatch.setattr(IndexingPipeline, "process_job", process_job)
    monkeypatch.setattr(IndexingService, "index", index)
    monkeypatch.setattr(EmbeddingService, "embed", embed)

    await dispatcher.create_and_enqueue(
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=ARTIFACT_ID,
    )

    process_job.assert_not_awaited()
    index.assert_not_awaited()
    embed.assert_not_called()
