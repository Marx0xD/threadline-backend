from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.features.authentication.dependencies.get_current_threadline_user import (
    get_current_threadline_user,
)
import app.features.source_intelligence.router as router_module
from app.features.source_intelligence.dependency.source_intellgence_dep import (
    get_source_intelligence_service,
)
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
from app.features.threadline_project.dependencies.project_service_dep import (
    get_threadline_project_service,
)
from app.main import app

PROJECT_ID = UUID("00000000-0000-0000-0000-000000000601")
OWNER_ID = UUID("00000000-0000-0000-0000-000000000602")
SNAPSHOT_ID = UUID("00000000-0000-0000-0000-000000000603")
PUBLIC_PROJECT_ID = "project-source-intelligence"
SNAPSHOT_HASH = "a" * 64
NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)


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


def get_snapshot_with_service(
    service: SimpleNamespace,
    *,
    public_project_id: str = PUBLIC_PROJECT_ID,
    resolved_project_id: UUID | None = PROJECT_ID,
):
    project_service = SimpleNamespace(
        get_project_by_id=AsyncMock(
            return_value=(
                SimpleNamespace(id=resolved_project_id)
                if resolved_project_id is not None
                else None
            )
        )
    )
    app.dependency_overrides[get_source_intelligence_service] = lambda: service
    app.dependency_overrides[get_current_threadline_user] = lambda: SimpleNamespace(
        id=OWNER_ID
    )
    app.dependency_overrides[get_threadline_project_service] = lambda: project_service
    try:
        response = TestClient(app).get(
            f"/api/v1/source-intelligence/projects/{public_project_id}/snapshots/"
            f"{SNAPSHOT_HASH}"
        )
    finally:
        app.dependency_overrides.clear()
    return response, project_service


def test_get_source_snapshot_resolves_owned_public_project_to_internal_id() -> None:
    snapshot = SimpleNamespace(
        id=SNAPSHOT_ID,
        project_id=PROJECT_ID,
        snapshot_hash=SNAPSHOT_HASH,
        head_commit=None,
        is_dirty=False,
        created_at=NOW,
        source_files=[],
    )
    service = SimpleNamespace(
        get_snapshot_by_project_id_and_hash=AsyncMock(return_value=snapshot)
    )

    response, project_service = get_snapshot_with_service(service)

    assert response.status_code == 200
    assert response.json()["data"]["project_id"] == str(PROJECT_ID)
    service.get_snapshot_by_project_id_and_hash.assert_awaited_once_with(
        project_id=PROJECT_ID,
        snapshot_hash=SNAPSHOT_HASH,
    )
    project_service.get_project_by_id.assert_awaited_once_with(
        PUBLIC_PROJECT_ID,
        owner_id=OWNER_ID,
    )


def test_get_source_snapshot_returns_404_for_nonexistent_public_project() -> None:
    service = SimpleNamespace(get_snapshot_by_project_id_and_hash=AsyncMock())

    response, project_service = get_snapshot_with_service(
        service,
        public_project_id="missing-project",
        resolved_project_id=None,
    )

    assert response.status_code == 404
    project_service.get_project_by_id.assert_awaited_once_with(
        "missing-project",
        owner_id=OWNER_ID,
    )
    service.get_snapshot_by_project_id_and_hash.assert_not_awaited()


def test_get_source_snapshot_hides_foreign_owned_public_project_as_404() -> None:
    service = SimpleNamespace(get_snapshot_by_project_id_and_hash=AsyncMock())

    response, project_service = get_snapshot_with_service(
        service,
        public_project_id="foreign-project",
        resolved_project_id=None,
    )

    assert response.status_code == 404
    project_service.get_project_by_id.assert_awaited_once_with(
        "foreign-project",
        owner_id=OWNER_ID,
    )
    service.get_snapshot_by_project_id_and_hash.assert_not_awaited()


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
