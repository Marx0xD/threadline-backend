from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.features.authentication.dependencies.get_current_threadline_user import (
    get_current_threadline_user,
)
from app.features.flow_diagnostics.dependencies.flow_diagnostic_dep import (
    get_flow_diagnostic_service,
)
from app.features.flow_diagnostics.router import (
    get_latest_diagnostic_report,
    get_diagnostic_report_by_id,
    list_diagnostic_reports_for_flow,
    list_diagnostic_reports_for_project,
    router,
)
from app.features.flow_diagnostics.schemas import PersistedFlowDiagnosticReport
from app.features.flow_diagnostics.service import FlowDiagnosticServiceError
from app.features.threadline_project.dependencies.project_service_dep import (
    get_threadline_project_service,
)
from app.main import app

PROJECT_ID = UUID("00000000-0000-0000-0000-000000000123")
OWNER_ID = UUID("00000000-0000-0000-0000-000000000124")
REPORT_ID = UUID("00000000-0000-0000-0000-000000000125")
OTHER_REPORT_ID = UUID("00000000-0000-0000-0000-000000000126")


def _report(
    report_id: UUID = REPORT_ID,
) -> PersistedFlowDiagnosticReport:
    return PersistedFlowDiagnosticReport.model_validate(
        {
            "report_id": str(report_id),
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
        "diagnose_flow": AsyncMock(return_value=_report()),
        "get_latest_report": AsyncMock(return_value=None),
        "get_report_by_id": AsyncMock(return_value=None),
        "list_reports_for_flow": AsyncMock(return_value=[]),
        "list_reports_for_project": AsyncMock(return_value=[]),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _install_http_overrides(service, *, internal_project_id=PROJECT_ID) -> None:
    project_service = SimpleNamespace(
        get_project_by_id=AsyncMock(
            return_value=SimpleNamespace(id=internal_project_id)
        )
    )
    app.dependency_overrides[get_threadline_project_service] = lambda: project_service
    app.dependency_overrides[get_current_threadline_user] = lambda: SimpleNamespace(
        id=OWNER_ID
    )
    app.dependency_overrides[get_flow_diagnostic_service] = lambda: service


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
async def test_latest_report_success() -> None:
    report = _report()
    service = _service(get_latest_report=AsyncMock(return_value=report))

    response = await get_latest_diagnostic_report(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        service=service,
    )

    assert response.data is report
    service.get_latest_report.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )


@pytest.mark.asyncio
async def test_latest_report_missing_returns_404() -> None:
    with pytest.raises(HTTPException) as raised:
        await get_latest_diagnostic_report(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            service=_service(),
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


@pytest.mark.parametrize(
    ("path", "service_method"),
    [
        (
            "/api/v1/flow-diagnostics/projects/public-project/flows/flow-1",
            "diagnose_flow",
        ),
        (
            "/api/v1/flow-diagnostics/projects/public-project/flows/flow-1/latest",
            "get_latest_report",
        ),
        (
            f"/api/v1/flow-diagnostics/projects/public-project/reports/{uuid4()}",
            "get_report_by_id",
        ),
        (
            "/api/v1/flow-diagnostics/projects/public-project/flows/flow-1/reports",
            "list_reports_for_flow",
        ),
        (
            "/api/v1/flow-diagnostics/projects/public-project/reports",
            "list_reports_for_project",
        ),
    ],
)
def test_all_diagnostic_routes_resolve_public_project_id_to_internal_uuid(
    path: str,
    service_method: str,
) -> None:
    report = _report()
    service = _service(
        diagnose_flow=AsyncMock(return_value=report),
        get_latest_report=AsyncMock(return_value=report),
        get_report_by_id=AsyncMock(return_value=report),
        list_reports_for_flow=AsyncMock(return_value=[report]),
        list_reports_for_project=AsyncMock(return_value=[report]),
    )
    _install_http_overrides(service)

    try:
        response = TestClient(app).request(
            "POST" if service_method == "diagnose_flow" else "GET",
            path,
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    response_data = response.json()["data"]
    if service_method.startswith("list_"):
        assert [item["report_id"] for item in response_data] == [str(REPORT_ID)]
    else:
        assert response_data["report_id"] == str(REPORT_ID)
    method = getattr(service, service_method)
    assert method.await_args.kwargs["project_id"] == PROJECT_ID


def test_report_by_id_is_not_exposed_through_another_public_project() -> None:
    other_project_id = uuid4()
    service = _service(get_report_by_id=AsyncMock(return_value=None))
    _install_http_overrides(service, internal_project_id=other_project_id)

    try:
        response = TestClient(app).get(
            f"/api/v1/flow-diagnostics/projects/project-b/reports/{uuid4()}"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    assert service.get_report_by_id.await_args.kwargs["project_id"] == other_project_id


def test_report_api_preserves_summary_and_evidence_references() -> None:
    report = PersistedFlowDiagnosticReport.model_validate(
        {
            **_report().model_dump(mode="json"),
            "summary": {
                "result": "issues_detected",
                "coverage": "partial",
                "highest_severity": "warning",
                "finding_count": 1,
                "observation_count": 0,
                "context_gap_count": 0,
            },
            "items": [
                {
                    "item_id": "error.captured_exception:event-1",
                    "kind": "finding",
                    "rule_id": "error.captured_exception",
                    "rule_version": 1,
                    "severity": "warning",
                    "title": "Exception captured",
                    "description": "The event contains explicit error evidence.",
                    "evidence_references": [
                        {
                            "evidence_type": "runtime_event",
                            "record_id": "event-1",
                        }
                    ],
                }
            ],
        }
    )
    service = _service(get_report_by_id=AsyncMock(return_value=report))
    _install_http_overrides(service)

    try:
        response = TestClient(app).get(
            f"/api/v1/flow-diagnostics/projects/public-project/reports/{uuid4()}"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["report_id"] == str(REPORT_ID)
    assert data["summary"] == {
        "result": "issues_detected",
        "coverage": "partial",
        "highest_severity": "warning",
        "finding_count": 1,
        "observation_count": 0,
        "context_gap_count": 0,
    }
    assert data["items"][0]["evidence_references"] == [
        {
            "evidence_type": "runtime_event",
            "record_id": "event-1",
            "path": None,
        }
    ]


def test_flow_report_api_returns_multiple_historical_reports() -> None:
    older = _report()
    newer = older.model_copy(
        update={
            "report_id": OTHER_REPORT_ID,
            "evidence_hash": "b" * 64,
        }
    )
    service = _service(list_reports_for_flow=AsyncMock(return_value=[newer, older]))
    _install_http_overrides(service)

    try:
        response = TestClient(app).get(
            "/api/v1/flow-diagnostics/projects/public-project/flows/flow-1/reports"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert [report["evidence_hash"] for report in response.json()["data"]] == [
        "b" * 64,
        "a" * 64,
    ]
    assert [report["report_id"] for report in response.json()["data"]] == [
        str(OTHER_REPORT_ID),
        str(REPORT_ID),
    ]
