from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    get_internal_flow_project_id,
)
from app.features.ingestion.models import RawRuntimeEvent
from app.features.runtime_evidence import router as router_module
from app.features.runtime_evidence.dependencies.runtime_evidence_service_dep import (
    run_time_dep_service,
)
from app.features.runtime_evidence.router import router
from app.features.runtime_evidence.schemas import (
    RuntimeEvidenceFlowSummary,
    RuntimeEvidenceItem,
)
from app.main import app


def test_runtime_evidence_routes_are_project_scoped_with_list_contracts() -> None:
    routes_by_path = {route.path: route for route in router.routes}
    expected_models = {
        "/runtime-evidence/projects/{project_id}/recent": (
            list[RuntimeEvidenceFlowSummary]
        ),
        "/runtime-evidence/projects/{project_id}/flows/{flow_id}/events": (
            list[RuntimeEvidenceItem]
        ),
        "/runtime-evidence/projects/{project_id}/correlations/"
        "{correlation_id}/events": list[RuntimeEvidenceItem],
        "/runtime-evidence/projects/{project_id}/errors/{flow_id}/events": (
            list[RuntimeEvidenceItem]
        ),
    }

    assert set(routes_by_path) == set(expected_models)
    for path, response_data_type in expected_models.items():
        route = routes_by_path[path]
        assert (
            route.response_model.model_fields["data"].annotation == response_data_type
        )
        assert any(
            dependency.call is get_internal_flow_project_id
            for dependency in route.dependant.dependencies
        )


def test_runtime_evidence_router_registers_no_unscoped_public_queries() -> None:
    paths = {route.path for route in router.routes}

    assert "/runtime-evidence/recent" not in paths
    assert "/runtime-evidence/flows/{flow_id}/events" not in paths
    assert "/runtime-evidence/correlations/{correlation_id}/events" not in paths
    assert "/runtime-evidence/errors/{flow_id}/events" not in paths


@pytest.mark.asyncio
async def test_runtime_evidence_handlers_pass_internal_project_id_to_service() -> None:
    project_id = uuid4()
    service = SimpleNamespace(
        get_recent_flows_by_project_id=AsyncMock(return_value=[]),
        get_events_by_project_and_flow_id=AsyncMock(return_value=[]),
        get_events_by_project_and_correlation_id=AsyncMock(return_value=[]),
        get_error_events_by_project_and_flow_id=AsyncMock(return_value=[]),
    )

    await router_module.get_recent_events(project_id=project_id, service=service)
    await router_module.get_flow_events(
        project_id=project_id,
        flow_id="shared-flow",
        service=service,
    )
    await router_module.get_corr_evnets(
        project_id=project_id,
        correlation_id="shared-correlation",
        service=service,
    )
    await router_module.get_threadline_events(
        project_id=project_id,
        flow_id="shared-flow",
        service=service,
    )

    service.get_recent_flows_by_project_id.assert_awaited_once_with(
        project_id=project_id
    )
    service.get_events_by_project_and_flow_id.assert_awaited_once_with(
        project_id=project_id,
        flow_id="shared-flow",
    )
    service.get_events_by_project_and_correlation_id.assert_awaited_once_with(
        project_id=project_id,
        correlation_id="shared-correlation",
    )
    service.get_error_events_by_project_and_flow_id.assert_awaited_once_with(
        project_id=project_id,
        flow_id="shared-flow",
    )


@pytest.mark.asyncio
async def test_runtime_evidence_unknown_public_project_returns_404() -> None:
    project_service = SimpleNamespace(get_project_by_id=AsyncMock(return_value=None))

    with pytest.raises(HTTPException) as raised:
        await get_internal_flow_project_id(
            project_service,
            SimpleNamespace(id=uuid4()),
            "missing-project",
        )

    assert raised.value.status_code == 404
    assert raised.value.detail == "Threadline project not found"


@pytest.mark.parametrize(
    ("path", "service_method"),
    [
        (
            "/api/v1/runtime-evidence/projects/public-project/flows/flow-1/events",
            "get_events_by_project_and_flow_id",
        ),
        (
            "/api/v1/runtime-evidence/projects/public-project/correlations/"
            "corr-1/events",
            "get_events_by_project_and_correlation_id",
        ),
        (
            "/api/v1/runtime-evidence/projects/public-project/errors/flow-1/events",
            "get_error_events_by_project_and_flow_id",
        ),
    ],
)
def test_runtime_evidence_event_endpoints_serialize_source_version_key_and_null(
    path: str,
    service_method: str,
) -> None:
    project_id = uuid4()
    source_version_key = uuid4()

    def make_runtime_event(event_id: str, key):
        return RawRuntimeEvent(
            id=uuid4(),
            sdk_name="threadline-python",
            sdk_version="1.0",
            event_id=event_id,
            event_kind="http.server",
            status="error",
            event_family="http",
            event_phase="completed",
            service_name="orders-api",
            environment="test",
            flow_id="flow-1",
            correlation_id="corr-1",
            event_timestamp="2026-01-01T00:00:00Z",
            received_at="2026-01-01T00:00:01Z",
            has_error=True,
            is_terminal=True,
            is_custom_user_step=False,
            raw_event={},
            indexed_fields={},
            metadata_json={},
            project_id=project_id,
            source_version_key=key,
        )

    service = SimpleNamespace(
        get_recent_flows_by_project_id=AsyncMock(return_value=[]),
        get_events_by_project_and_flow_id=AsyncMock(return_value=[]),
        get_events_by_project_and_correlation_id=AsyncMock(return_value=[]),
        get_error_events_by_project_and_flow_id=AsyncMock(return_value=[]),
    )
    getattr(service, service_method).return_value = [
        make_runtime_event("evt-with-key", source_version_key),
        make_runtime_event("evt-with-null", None),
    ]
    app.dependency_overrides[get_internal_flow_project_id] = lambda: project_id
    app.dependency_overrides[run_time_dep_service] = lambda: service

    try:
        response = TestClient(app).get(path)
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert [item["source_version_key"] for item in response.json()["data"]] == [
        str(source_version_key),
        None,
    ]


def test_recent_flow_endpoint_serializes_latest_source_version_key() -> None:
    project_id = uuid4()
    source_version_key = uuid4()
    service = SimpleNamespace(
        get_recent_flows_by_project_id=AsyncMock(
            return_value=[
                {
                    "flow_id": "flow-1",
                    "service_name": "orders-api",
                    "environment": "test",
                    "started_at": "2026-01-01T00:00:00Z",
                    "last_event_at": "2026-01-01T00:01:00Z",
                    "event_count": 2,
                    "has_error": True,
                    "is_terminal": True,
                    "source_version_key": source_version_key,
                }
            ]
        ),
        get_events_by_project_and_flow_id=AsyncMock(return_value=[]),
        get_events_by_project_and_correlation_id=AsyncMock(return_value=[]),
        get_error_events_by_project_and_flow_id=AsyncMock(return_value=[]),
    )
    app.dependency_overrides[get_internal_flow_project_id] = lambda: project_id
    app.dependency_overrides[run_time_dep_service] = lambda: service

    try:
        response = TestClient(app).get(
            "/api/v1/runtime-evidence/projects/public-project/recent"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["data"][0]["source_version_key"] == str(source_version_key)
