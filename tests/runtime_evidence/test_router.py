from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    get_internal_flow_project_id,
)
from app.features.runtime_evidence import router as router_module
from app.features.runtime_evidence.router import router
from app.features.runtime_evidence.schemas import (
    RuntimeEvidenceFlowSummary,
    RuntimeEvidenceItem,
)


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
        assert route.response_model.model_fields["data"].annotation == response_data_type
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
        await get_internal_flow_project_id("missing-project", project_service)

    assert raised.value.status_code == 404
    assert raised.value.detail == "Threadline project not found"
