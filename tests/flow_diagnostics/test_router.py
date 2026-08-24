from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.features.flow_diagnostics.router import (
    get_diagnostic_report_by_id,
    list_diagnostic_reports_for_flow,
    list_diagnostic_reports_for_project,
    router,
)
from app.features.flow_diagnostics.schemas import FlowDiagnosticReport
from app.features.flow_diagnostics.service import FlowDiagnosticServiceError

PROJECT_ID = UUID("00000000-0000-0000-0000-000000000123")


def _report() -> FlowDiagnosticReport:
    return FlowDiagnosticReport.model_validate(
        {
            "reconstructed_flow_case_id": str(uuid4()),
            "project_id": str(PROJECT_ID),
            "flow_id": "flow-1",
            "reconstruction_version": 1,
            "diagnostic_ruleset_version": 1,
            "evidence_hash": "a" * 64,
            "availability": [],
            "summary": {
                "result": "no_issues_detected",
                "coverage": "complete",
                "highest_severity": None,
                "finding_count": 0,
                "observation_count": 0,
                "context_gap_count": 0,
            },
            "items": [],
        }
    )


def _service(**overrides):
    values = {
        "get_report_by_id": AsyncMock(return_value=None),
        "list_reports_for_flow": AsyncMock(return_value=[]),
        "list_reports_for_project": AsyncMock(return_value=[]),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_read_routes_declare_api_response_models() -> None:
    routes = {route.path: route for route in router.routes}
    expected_paths = {
        "/flow-diagnostics/projects/{project_id}/reports/{report_id}",
        "/flow-diagnostics/projects/{project_id}/flows/{flow_id}/reports",
        "/flow-diagnostics/projects/{project_id}/reports",
    }

    assert expected_paths.issubset(routes)
    for path in expected_paths:
        assert "data" in routes[path].response_model.model_fields


@pytest.mark.asyncio
async def test_report_by_id_success() -> None:
    report = _report()
    report_id = uuid4()
    service = _service(get_report_by_id=AsyncMock(return_value=report))

    response = await get_diagnostic_report_by_id(
        project_id=PROJECT_ID,
        report_id=report_id,
        service=service,
    )

    assert response.data is report
    service.get_report_by_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        report_id=report_id,
    )


@pytest.mark.asyncio
async def test_report_by_id_missing_returns_404() -> None:
    service = _service()

    with pytest.raises(HTTPException) as raised:
        await get_diagnostic_report_by_id(
            project_id=PROJECT_ID,
            report_id=uuid4(),
            service=service,
        )

    assert raised.value.status_code == 404


@pytest.mark.asyncio
async def test_flow_report_list_success_passes_pagination() -> None:
    reports = [_report()]
    service = _service(list_reports_for_flow=AsyncMock(return_value=reports))

    response = await list_diagnostic_reports_for_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        service=service,
        limit=25,
        offset=10,
    )

    assert response.data == reports
    service.list_reports_for_flow.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        limit=25,
        offset=10,
    )


@pytest.mark.asyncio
async def test_flow_report_list_empty_is_success() -> None:
    response = await list_diagnostic_reports_for_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        service=_service(),
        limit=50,
        offset=0,
    )

    assert response.data == []


@pytest.mark.asyncio
async def test_project_report_list_success_passes_pagination() -> None:
    reports = [_report()]
    service = _service(list_reports_for_project=AsyncMock(return_value=reports))

    response = await list_diagnostic_reports_for_project(
        project_id=PROJECT_ID,
        service=service,
        limit=15,
        offset=4,
    )

    assert response.data == reports
    service.list_reports_for_project.assert_awaited_once_with(
        project_id=PROJECT_ID,
        limit=15,
        offset=4,
    )


@pytest.mark.asyncio
async def test_project_report_list_empty_is_success() -> None:
    response = await list_diagnostic_reports_for_project(
        project_id=PROJECT_ID,
        service=_service(),
        limit=50,
        offset=0,
    )

    assert response.data == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "handler,service_method,handler_kwargs",
    [
        (
            get_diagnostic_report_by_id,
            "get_report_by_id",
            {"report_id": uuid4()},
        ),
        (
            list_diagnostic_reports_for_flow,
            "list_reports_for_flow",
            {"flow_id": "flow-1", "limit": 50, "offset": 0},
        ),
        (
            list_diagnostic_reports_for_project,
            "list_reports_for_project",
            {"limit": 50, "offset": 0},
        ),
    ],
)
async def test_read_endpoints_map_expected_service_errors_to_500(
    handler,
    service_method: str,
    handler_kwargs: dict,
) -> None:
    service = _service(
        **{
            service_method: AsyncMock(
                side_effect=FlowDiagnosticServiceError("read failed")
            )
        }
    )

    with pytest.raises(HTTPException) as raised:
        await handler(project_id=PROJECT_ID, service=service, **handler_kwargs)

    assert raised.value.status_code == 500
