from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

import app.workers.indexing_worker as worker_module
from app.features.indexing_retrieval.indexing_pipeline import IndexingPipeline


JOB_ID = UUID("33333333-3333-3333-3333-333333333333")


def _worker_dependencies(monkeypatch):
    db = Mock(spec=AsyncSession)
    session_context = AsyncMock()
    session_context.__aenter__.return_value = db
    session_factory = Mock(return_value=session_context)
    pipeline = Mock(spec=IndexingPipeline)
    pipeline.process_job = AsyncMock()
    build_pipeline = Mock(return_value=pipeline)
    monkeypatch.setattr(worker_module, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(
        worker_module,
        "build_indexing_pipeline",
        build_pipeline,
    )
    return db, session_context, session_factory, pipeline, build_pipeline


@pytest.mark.asyncio
async def test_process_indexing_job_parses_string_id_and_runs_pipeline(monkeypatch):
    db, session_context, session_factory, pipeline, build_pipeline = (
        _worker_dependencies(monkeypatch)
    )

    await worker_module.process_indexing_job.original_func(str(JOB_ID))

    session_factory.assert_called_once_with()
    session_context.__aenter__.assert_awaited_once_with()
    build_pipeline.assert_called_once_with(db)
    pipeline.process_job.assert_awaited_once_with(JOB_ID)
    session_context.__aexit__.assert_awaited_once_with(None, None, None)


@pytest.mark.asyncio
async def test_process_indexing_job_rejects_invalid_uuid_before_opening_session(
    monkeypatch,
):
    _, _, session_factory, pipeline, build_pipeline = _worker_dependencies(
        monkeypatch
    )

    with pytest.raises(ValueError):
        await worker_module.process_indexing_job.original_func("not-a-uuid")

    session_factory.assert_not_called()
    build_pipeline.assert_not_called()
    pipeline.process_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_indexing_job_propagates_pipeline_failure(monkeypatch):
    _, session_context, _, pipeline, _ = _worker_dependencies(monkeypatch)
    error = RuntimeError("indexing failed")
    pipeline.process_job.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await worker_module.process_indexing_job.original_func(str(JOB_ID))

    assert caught.value is error
    pipeline.process_job.assert_awaited_once_with(JOB_ID)
    assert session_context.__aexit__.await_count == 1
