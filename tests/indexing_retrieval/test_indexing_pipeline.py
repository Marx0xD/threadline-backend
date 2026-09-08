from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call
from uuid import UUID

import pytest

from app.features.indexing_retrieval.artifact_loader import ArtifactLoader
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.indexing_retrieval.indexing_pipeline import IndexingPipeline
from app.features.indexing_retrieval.indexing_service import IndexingService
from app.features.indexing_retrieval.schemas import (
    DatabaseInsightPayload,
    IndexableArtifact,
    SourceSymbolPayload,
)


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
ARTIFACT_ID = UUID("22222222-2222-2222-2222-222222222222")
JOB_ID = UUID("33333333-3333-3333-3333-333333333333")
DATABASE_INSIGHT_PATH = "raw_event.database.insights[0]"


def _job(
    *,
    artifact_type: ArtifactType = ArtifactType.SOURCE_SYMBOL,
    artifact_path: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=JOB_ID,
        project_id=PROJECT_ID,
        artifact_type=artifact_type,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )


def _artifact(
    *,
    artifact_type: ArtifactType = ArtifactType.SOURCE_SYMBOL,
    artifact_path: str | None = None,
) -> IndexableArtifact:
    if artifact_type == ArtifactType.DATABASE_INSIGHT:
        payload = DatabaseInsightPayload(
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            insight_type="SLOW_QUERY",
            description="Query exceeded expected duration",
        )
    else:
        payload = SourceSymbolPayload(
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            name="process_payment",
            symbol_type="function",
            file_path="app/payments.py",
        )

    return IndexableArtifact(
        project_id=PROJECT_ID,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
        payload=payload,
    )


def _pipeline() -> tuple[
    IndexingPipeline,
    AsyncMock,
    AsyncMock,
    AsyncMock,
]:
    job_service = AsyncMock(spec=IndexingJobService)
    artifact_loader = AsyncMock(spec=ArtifactLoader)
    indexing_service = AsyncMock(spec=IndexingService)
    pipeline = IndexingPipeline(
        job_service=job_service,
        artifact_loader=artifact_loader,
        indexing_service=indexing_service,
    )
    return pipeline, job_service, artifact_loader, indexing_service


def _track_calls(
    job_service: AsyncMock,
    artifact_loader: AsyncMock,
    indexing_service: AsyncMock,
) -> Mock:
    tracker = Mock()
    tracker.attach_mock(job_service.get_job, "get_job")
    tracker.attach_mock(job_service.mark_running, "mark_running")
    tracker.attach_mock(artifact_loader.load, "load")
    tracker.attach_mock(indexing_service.index, "index")
    tracker.attach_mock(job_service.mark_completed, "mark_completed")
    tracker.attach_mock(job_service.mark_failed, "mark_failed")
    return tracker


@pytest.mark.asyncio
async def test_process_job_runs_each_step_in_order():
    pipeline, job_service, artifact_loader, indexing_service = _pipeline()
    job = _job()
    artifact = _artifact()
    job_service.get_job.return_value = job
    artifact_loader.load.return_value = artifact
    tracker = _track_calls(job_service, artifact_loader, indexing_service)

    result = await pipeline.process_job(JOB_ID)

    assert result is None
    assert tracker.mock_calls == [
        call.get_job(JOB_ID),
        call.mark_running(job),
        call.load(
            project_id=job.project_id,
            artifact_type=job.artifact_type,
            artifact_id=job.artifact_id,
            artifact_path=job.artifact_path,
        ),
        call.index(artifact),
        call.mark_completed(job),
    ]
    job_service.mark_failed.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_raises_when_job_is_missing():
    pipeline, job_service, artifact_loader, indexing_service = _pipeline()
    job_service.get_job.return_value = None

    with pytest.raises(ValueError, match=f"job_id={JOB_ID}"):
        await pipeline.process_job(JOB_ID)

    job_service.mark_running.assert_not_awaited()
    artifact_loader.load.assert_not_awaited()
    indexing_service.index.assert_not_awaited()
    job_service.mark_completed.assert_not_awaited()
    job_service.mark_failed.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_marks_failed_when_artifact_loading_fails():
    pipeline, job_service, artifact_loader, indexing_service = _pipeline()
    job = _job()
    error = RuntimeError("artifact loading failed")
    job_service.get_job.return_value = job
    artifact_loader.load.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await pipeline.process_job(JOB_ID)

    assert caught.value is error
    job_service.mark_running.assert_awaited_once_with(job)
    job_service.mark_failed.assert_awaited_once_with(job, error)
    indexing_service.index.assert_not_awaited()
    job_service.mark_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_marks_failed_when_indexing_fails():
    pipeline, job_service, artifact_loader, indexing_service = _pipeline()
    job = _job()
    artifact = _artifact()
    error = RuntimeError("indexing failed")
    job_service.get_job.return_value = job
    artifact_loader.load.return_value = artifact
    indexing_service.index.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await pipeline.process_job(JOB_ID)

    assert caught.value is error
    job_service.mark_failed.assert_awaited_once_with(job, error)
    job_service.mark_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_job_marks_failed_when_mark_completed_fails():
    pipeline, job_service, artifact_loader, indexing_service = _pipeline()
    job = _job()
    artifact = _artifact()
    error = RuntimeError("completion update failed")
    job_service.get_job.return_value = job
    artifact_loader.load.return_value = artifact
    job_service.mark_completed.side_effect = error
    tracker = _track_calls(job_service, artifact_loader, indexing_service)

    with pytest.raises(RuntimeError) as caught:
        await pipeline.process_job(JOB_ID)

    assert caught.value is error
    assert tracker.mock_calls == [
        call.get_job(JOB_ID),
        call.mark_running(job),
        call.load(
            project_id=job.project_id,
            artifact_type=job.artifact_type,
            artifact_id=job.artifact_id,
            artifact_path=job.artifact_path,
        ),
        call.index(artifact),
        call.mark_completed(job),
        call.mark_failed(job, error),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("artifact_type", "artifact_path"),
    [
        (ArtifactType.SOURCE_SYMBOL, None),
        (ArtifactType.DATABASE_INSIGHT, DATABASE_INSIGHT_PATH),
    ],
    ids=["top-level-artifact", "nested-artifact"],
)
async def test_process_job_forwards_artifact_path(
    artifact_type: ArtifactType,
    artifact_path: str | None,
):
    pipeline, job_service, artifact_loader, _ = _pipeline()
    job = _job(
        artifact_type=artifact_type,
        artifact_path=artifact_path,
    )
    artifact = _artifact(
        artifact_type=artifact_type,
        artifact_path=artifact_path,
    )
    job_service.get_job.return_value = job
    artifact_loader.load.return_value = artifact

    await pipeline.process_job(JOB_ID)

    artifact_loader.load.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_type=artifact_type,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )


@pytest.mark.asyncio
async def test_process_job_propagates_mark_running_failure_without_marking_failed():
    pipeline, job_service, artifact_loader, indexing_service = _pipeline()
    job = _job()
    error = RuntimeError("running update failed")
    job_service.get_job.return_value = job
    job_service.mark_running.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await pipeline.process_job(JOB_ID)

    assert caught.value is error
    job_service.mark_failed.assert_not_awaited()
    artifact_loader.load.assert_not_awaited()
    indexing_service.index.assert_not_awaited()
    job_service.mark_completed.assert_not_awaited()
