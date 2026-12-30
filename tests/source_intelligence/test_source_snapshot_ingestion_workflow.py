import inspect
import uuid
from types import SimpleNamespace
from typing import Literal, cast
from unittest.mock import AsyncMock, Mock, call

import pytest

import app.features.source_intelligence.ingestion_workflow as workflow_module
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_dispatch import (
    IndexingJobDispatcher,
)
from app.features.source_intelligence.ingestion_workflow import (
    SourceSnapshotIngestionWorkflow,
)
from app.features.source_intelligence.schemas import (
    SourceSnapshotBatchUploadRequest,
    SourceSnapshotBatchUploadResponse,
)
from app.features.source_intelligence.service import (
    SourceSnapshotBatchIngestionResult,
    SourceSnapshotService,
    SourceSnapshotServiceError,
)
from app.features.source_linking.coordinator import SourceLinkingCoordinator

PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000301")
FIRST_KEY = uuid.UUID("00000000-0000-0000-0000-000000000302")
SECOND_KEY = uuid.UUID("00000000-0000-0000-0000-000000000303")
FIRST_SYMBOL_ID = uuid.UUID("00000000-0000-0000-0000-000000000304")
SECOND_SYMBOL_ID = uuid.UUID("00000000-0000-0000-0000-000000000305")


def make_payload(
    source_version_key: uuid.UUID = FIRST_KEY,
) -> SourceSnapshotBatchUploadRequest:
    return SourceSnapshotBatchUploadRequest(
        snapshots=[
            {
                "source_version_key": source_version_key,
                "snapshot_hash": "a" * 64,
                "head_commit": None,
                "is_dirty": False,
                "files": [],
            }
        ]
    )


def make_response(
    *items: tuple[uuid.UUID, Literal["accepted", "existing"]],
) -> SourceSnapshotBatchUploadResponse:
    return SourceSnapshotBatchUploadResponse(
        results=[
            {
                "source_version_key": source_version_key,
                "snapshot_hash": f"{index:x}" * 64,
                "status": status,
            }
            for index, (source_version_key, status) in enumerate(items, start=1)
        ]
    )


def make_workflow(
    *,
    response: SourceSnapshotBatchUploadResponse,
    created_source_symbol_ids: tuple[uuid.UUID, ...] = (),
) -> tuple[
    SourceSnapshotIngestionWorkflow,
    AsyncMock,
    AsyncMock,
    AsyncMock,
]:
    ingest = AsyncMock(
        return_value=SourceSnapshotBatchIngestionResult(
            project_id=PROJECT_ID,
            response=response,
            created_source_symbol_ids=created_source_symbol_ids,
        )
    )
    coordinate = AsyncMock()
    dispatch = AsyncMock()
    service = cast(
        SourceSnapshotService,
        SimpleNamespace(ingest_snapshot_metadata_batch=ingest),
    )
    coordinator = cast(
        SourceLinkingCoordinator,
        SimpleNamespace(handle_source_snapshot_ready=coordinate),
    )
    dispatcher = cast(
        IndexingJobDispatcher,
        SimpleNamespace(create_and_enqueue=dispatch),
    )
    return (
        SourceSnapshotIngestionWorkflow(
            source_snapshot_service=service,
            source_linking_coordinator=coordinator,
            indexing_job_dispatcher=dispatcher,
        ),
        ingest,
        coordinate,
        dispatch,
    )


@pytest.mark.asyncio
async def test_ingest_coordinates_accepted_result_and_returns_exact_response() -> None:
    payload = make_payload()
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate, dispatch = make_workflow(response=response)

    result = await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=payload,
    )

    assert result is response
    ingest.assert_awaited_once_with(
        raw_ingestion_key="raw-key",
        payload=payload,
    )
    coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=FIRST_KEY,
    )
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_ingest_coordinates_existing_result() -> None:
    response = make_response((FIRST_KEY, "existing"))
    workflow, _, coordinate, _ = make_workflow(response=response)

    await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=make_payload(),
    )

    coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=FIRST_KEY,
    )


@pytest.mark.asyncio
async def test_ingest_coordinates_distinct_keys_in_response_order() -> None:
    response = make_response(
        (FIRST_KEY, "accepted"),
        (SECOND_KEY, "existing"),
    )
    workflow, _, coordinate, _ = make_workflow(response=response)

    await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=make_payload(),
    )

    assert coordinate.await_args_list == [
        call(project_id=PROJECT_ID, source_version_key=FIRST_KEY),
        call(project_id=PROJECT_ID, source_version_key=SECOND_KEY),
    ]


@pytest.mark.asyncio
async def test_ingest_coordinates_duplicate_key_only_once() -> None:
    response = make_response(
        (FIRST_KEY, "accepted"),
        (FIRST_KEY, "accepted"),
        (SECOND_KEY, "existing"),
        (FIRST_KEY, "accepted"),
    )
    workflow, _, coordinate, _ = make_workflow(response=response)

    await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=make_payload(),
    )

    assert coordinate.await_args_list == [
        call(project_id=PROJECT_ID, source_version_key=FIRST_KEY),
        call(project_id=PROJECT_ID, source_version_key=SECOND_KEY),
    ]


@pytest.mark.asyncio
async def test_ingest_does_not_dispatch_when_source_persistence_fails() -> None:
    expected_error = SourceSnapshotServiceError(
        "source-symbol persistence failed"
    )
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate, dispatch = make_workflow(response=response)
    ingest.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await workflow.ingest_snapshot_metadata_batch(
            raw_ingestion_key="raw-key",
            payload=make_payload(),
        )

    assert exc_info.value is expected_error
    dispatch.assert_not_awaited()
    coordinate.assert_not_awaited()


@pytest.mark.asyncio
async def test_ingest_propagates_coordinator_failure_without_fallback() -> None:
    expected_error = RuntimeError("source linking failed")
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate, _ = make_workflow(response=response)
    coordinate.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await workflow.ingest_snapshot_metadata_batch(
            raw_ingestion_key="raw-key",
            payload=make_payload(),
        )

    assert exc_info.value is expected_error
    ingest.assert_awaited_once()
    coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=FIRST_KEY,
    )


@pytest.mark.asyncio
async def test_ingest_dispatches_one_created_source_symbol_after_persistence() -> None:
    payload = make_payload()
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate, dispatch = make_workflow(
        response=response,
        created_source_symbol_ids=(FIRST_SYMBOL_ID,),
    )
    calls = Mock()
    calls.attach_mock(ingest, "ingest")
    calls.attach_mock(dispatch, "dispatch")
    calls.attach_mock(coordinate, "coordinate")

    result = await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=payload,
    )

    assert result is response
    assert calls.mock_calls == [
        call.ingest(raw_ingestion_key="raw-key", payload=payload),
        call.dispatch(
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=FIRST_SYMBOL_ID,
            artifact_path=None,
        ),
        call.coordinate(
            project_id=PROJECT_ID,
            source_version_key=FIRST_KEY,
        ),
    ]


@pytest.mark.asyncio
async def test_ingest_dispatches_each_created_source_symbol_once() -> None:
    response = make_response((FIRST_KEY, "accepted"))
    workflow, _, _, dispatch = make_workflow(
        response=response,
        created_source_symbol_ids=(FIRST_SYMBOL_ID, SECOND_SYMBOL_ID),
    )

    await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=make_payload(),
    )

    assert dispatch.await_args_list == [
        call(
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=FIRST_SYMBOL_ID,
            artifact_path=None,
        ),
        call(
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=SECOND_SYMBOL_ID,
            artifact_path=None,
        ),
    ]


def test_source_ingestion_workflow_has_no_direct_taskiq_dispatch() -> None:
    assert ".kiq(" not in inspect.getsource(workflow_module)
    assert not hasattr(workflow_module, "process_indexing_job")
