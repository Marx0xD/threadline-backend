import uuid
from types import SimpleNamespace
from typing import Literal, cast
from unittest.mock import AsyncMock, call

import pytest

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
)
from app.features.source_linking.coordinator import SourceLinkingCoordinator

PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000301")
FIRST_KEY = uuid.UUID("00000000-0000-0000-0000-000000000302")
SECOND_KEY = uuid.UUID("00000000-0000-0000-0000-000000000303")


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
) -> tuple[SourceSnapshotIngestionWorkflow, AsyncMock, AsyncMock]:
    ingest = AsyncMock(
        return_value=SourceSnapshotBatchIngestionResult(
            project_id=PROJECT_ID,
            response=response,
        )
    )
    coordinate = AsyncMock()
    service = cast(
        SourceSnapshotService,
        SimpleNamespace(ingest_snapshot_metadata_batch=ingest),
    )
    coordinator = cast(
        SourceLinkingCoordinator,
        SimpleNamespace(handle_source_snapshot_ready=coordinate),
    )
    return (
        SourceSnapshotIngestionWorkflow(
            source_snapshot_service=service,
            source_linking_coordinator=coordinator,
        ),
        ingest,
        coordinate,
    )


@pytest.mark.asyncio
async def test_ingest_coordinates_accepted_result_and_returns_exact_response() -> None:
    payload = make_payload()
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate = make_workflow(response=response)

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


@pytest.mark.asyncio
async def test_ingest_coordinates_existing_result() -> None:
    response = make_response((FIRST_KEY, "existing"))
    workflow, _, coordinate = make_workflow(response=response)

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
    workflow, _, coordinate = make_workflow(response=response)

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
    workflow, _, coordinate = make_workflow(response=response)

    await workflow.ingest_snapshot_metadata_batch(
        raw_ingestion_key="raw-key",
        payload=make_payload(),
    )

    assert coordinate.await_args_list == [
        call(project_id=PROJECT_ID, source_version_key=FIRST_KEY),
        call(project_id=PROJECT_ID, source_version_key=SECOND_KEY),
    ]


@pytest.mark.asyncio
async def test_ingest_propagates_service_failure_without_coordination() -> None:
    expected_error = RuntimeError("snapshot ingestion failed")
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate = make_workflow(response=response)
    ingest.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await workflow.ingest_snapshot_metadata_batch(
            raw_ingestion_key="raw-key",
            payload=make_payload(),
        )

    assert exc_info.value is expected_error
    coordinate.assert_not_awaited()


@pytest.mark.asyncio
async def test_ingest_propagates_coordinator_failure_without_fallback() -> None:
    expected_error = RuntimeError("source linking failed")
    response = make_response((FIRST_KEY, "accepted"))
    workflow, ingest, coordinate = make_workflow(response=response)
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
