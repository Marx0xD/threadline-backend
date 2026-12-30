from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

import app.features.source_intelligence.router as router_module
from app.features.source_intelligence.router import router
from app.features.source_intelligence.schemas import (
    SourceSnapshotBatchUploadRequest,
    SourceSnapshotBatchUploadResponse,
    SourceSnapshotResponse,
)
from app.features.source_intelligence.service import (
    InvalidSourceSnapshotIngestionKeyError,
    SourceVersionConflictError,
)


def _route(path: str, method: str) -> APIRoute:
    for route in router.routes:
        if (
            isinstance(route, APIRoute)
            and route.path == path
            and method in route.methods
        ):
            return route

    raise AssertionError(f"Route {method} {path} was not registered")


def test_source_intelligence_routes_have_response_contracts() -> None:
    get_route = _route(
        "/source-intelligence/projects/{project_id}/snapshots/{snapshot_hash}",
        "GET",
    )
    post_route = _route("/source-intelligence/snapshots", "POST")

    assert (
        get_route.response_model.model_fields["data"].annotation
        == SourceSnapshotResponse
    )
    assert (
        post_route.response_model.model_fields["data"].annotation
        == SourceSnapshotBatchUploadResponse
    )
    assert post_route.status_code == 200


def test_source_intelligence_routes_register_expected_methods() -> None:
    route_methods = {
        (route.path, method)
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }

    assert route_methods == {
        (
            "/source-intelligence/projects/{project_id}/snapshots/{snapshot_hash}",
            "GET",
        ),
        ("/source-intelligence/snapshots", "POST"),
    }


def _batch_payload() -> SourceSnapshotBatchUploadRequest:
    return SourceSnapshotBatchUploadRequest(
        snapshots=[
            {
                "source_version_key": str(uuid4()),
                "snapshot_hash": "a" * 64,
                "head_commit": None,
                "is_dirty": False,
                "files": [],
            }
        ]
    )


@pytest.mark.asyncio
async def test_batch_ingestion_returns_declared_batch_response() -> None:
    payload = _batch_payload()
    expected = SourceSnapshotBatchUploadResponse(
        results=[
            {
                "source_version_key": payload.snapshots[0].source_version_key,
                "snapshot_hash": "a" * 64,
                "status": "accepted",
            }
        ]
    )
    workflow = SimpleNamespace(
        ingest_snapshot_metadata_batch=lambda **_: None,
    )

    async def ingest(**_):
        return expected

    workflow.ingest_snapshot_metadata_batch = ingest
    response = await router_module.ingest_source_snapshots(
        payload=payload,
        workflow=workflow,
        ingestion_key="raw-key",
    )

    assert response.data == expected
    assert response.message == "Source snapshots ingested"


@pytest.mark.asyncio
async def test_batch_ingestion_maps_conflict_to_http_409() -> None:
    async def ingest(**_):
        raise SourceVersionConflictError("conflict")

    workflow = SimpleNamespace(ingest_snapshot_metadata_batch=ingest)

    with pytest.raises(HTTPException) as exc_info:
        await router_module.ingest_source_snapshots(
            payload=_batch_payload(),
            workflow=workflow,
            ingestion_key="raw-key",
        )

    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_batch_ingestion_preserves_invalid_key_http_401() -> None:
    async def ingest(**_):
        raise InvalidSourceSnapshotIngestionKeyError("invalid")

    workflow = SimpleNamespace(ingest_snapshot_metadata_batch=ingest)

    with pytest.raises(HTTPException) as exc_info:
        await router_module.ingest_source_snapshots(
            payload=_batch_payload(),
            workflow=workflow,
            ingestion_key="bad-key",
        )

    assert exc_info.value.status_code == 401
