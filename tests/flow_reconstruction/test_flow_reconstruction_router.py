import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

import app.features.flow_reconstruction.router as router_module
from app.features.flow_reconstruction.reconstructor import FlowEvidenceNotFoundError
from app.features.flow_reconstruction.router import router
from app.features.flow_reconstruction.schemas import (
    ReconstructedCaseFile,
    ReconstructedFlowCaseResponse,
)


def make_case(flow_id="flow_123", source_version_key=None):
    return SimpleNamespace(
        id=UUID("00000000-0000-0000-0000-000000000001"),
        project_id="project_123",
        flow_id=flow_id,
        service_name="orders-api",
        source_version_key=source_version_key,
        environment="test",
        terminal_state="completed",
        started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        completed_at=datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
        duration_ms=1000,
        http_method="GET",
        http_route="/orders",
        http_status_code=200,
        has_error=False,
        error_count=0,
        db_query_count=3,
        db_duration_ms=42,
        reconstruction_version=1,
        evidence_event_count=2,
        evidence_hash="evidence_hash_123",
        case_file={
            "case": {
                "project_id": "project_123",
                "flow_id": flow_id,
                "reconstruction_version": "1",
            },
            "request": {},
            "timeline": [],
            "operations": [],
            "db": {},
            "errors": [],
            "evidence": {},
        },
        case_metadata={"builder": "FlowCaseBuilder"},
        created_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
    )


def json_response_body(response: JSONResponse):
    return json.loads(response.body.decode("utf-8"))


def route(path: str, method: str) -> APIRoute:
    for registered_route in router.routes:
        if (
            isinstance(registered_route, APIRoute)
            and registered_route.path == path
            and method in registered_route.methods
        ):
            return registered_route

    raise AssertionError(f"Route {method} {path} was not registered")


def test_reconstructed_case_file_serializes_persisted_sections() -> None:
    source_version = {
        "source_version_key": "00000000-0000-0000-0000-000000000002",
        "source_event_id": "event-123",
        "selection_rule": "terminal_keyed_event",
    }
    db = {
        "query_count": 3,
        "duration_ms": 42,
    }

    case_file = ReconstructedCaseFile.model_validate(
        {
            "source_version": source_version,
            "db": db,
        }
    )

    serialized = case_file.model_dump(mode="json")

    assert serialized["source_version"] == source_version
    assert serialized["db"] == db
    assert serialized["warnings"] == []


class FakeReconstructor:
    def __init__(self):
        self.case = make_case()
        self.cases = [make_case("flow_1"), make_case("flow_2")]
        self.raise_missing_evidence = False
        self.calls = []

    async def reconstruct_flow(self, *, project_id: str, flow_id: str):
        self.calls.append(("reconstruct_flow", project_id, flow_id))
        if self.raise_missing_evidence:
            raise FlowEvidenceNotFoundError("missing")
        return self.case

    async def reconstruct_many_flows(self, *, project_id: str, flow_ids: list[str]):
        self.calls.append(("reconstruct_many_flows", project_id, flow_ids))
        if self.raise_missing_evidence:
            raise FlowEvidenceNotFoundError("missing")
        return self.cases

    async def get_or_reconstruct_flow(self, *, project_id: str, flow_id: str):
        self.calls.append(("get_or_reconstruct_flow", project_id, flow_id))
        if self.raise_missing_evidence:
            raise FlowEvidenceNotFoundError("missing")
        return self.case

    async def get_or_reconstruct_many_flows(
        self,
        *,
        project_id: str,
        flow_ids: list[str],
    ):
        self.calls.append(("get_or_reconstruct_many_flows", project_id, flow_ids))
        if self.raise_missing_evidence:
            raise FlowEvidenceNotFoundError("missing")
        return self.cases


class FakeFlowReconstructionService:
    def __init__(self):
        self.case = make_case()
        self.cases = [make_case("flow_1"), make_case("flow_2")]
        self.calls = []

    async def get_case_by_project_and_flow(self, *, project_id: str, flow_id: str):
        self.calls.append(("get_case_by_project_and_flow", project_id, flow_id))
        return self.case

    async def get_cases_by_project_and_flow_ids(
        self,
        *,
        project_id: str,
        flow_ids: list[str],
    ):
        self.calls.append(("get_cases_by_project_and_flow_ids", project_id, flow_ids))
        return self.cases

    async def list_cases_by_project_id(
        self,
        *,
        project_id: str,
        limit: int = 50,
        offset: int = 0,
    ):
        self.calls.append(("list_cases_by_project_id", project_id, limit, offset))
        return self.cases


def test_flow_reconstruction_routes_have_response_contracts() -> None:
    assert (
        route(
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows/{flow_id}",
            "POST",
        )
        .response_model.model_fields["data"]
        .annotation
        == ReconstructedFlowCaseResponse
    )
    assert (
        route(
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows",
            "POST",
        )
        .response_model.model_fields["data"]
        .annotation
        == list[ReconstructedFlowCaseResponse]
    )
    assert (
        route(
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows/{flow_id}/cached",
            "POST",
        )
        .response_model.model_fields["data"]
        .annotation
        == ReconstructedFlowCaseResponse
    )
    assert (
        route(
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows/cache",
            "POST",
        )
        .response_model.model_fields["data"]
        .annotation
        == list[ReconstructedFlowCaseResponse]
    )
    assert (
        route(
            "/flow-reconstruction/cases/projects/{project_id}/flows/{flow_id}",
            "GET",
        )
        .response_model.model_fields["data"]
        .annotation
        == ReconstructedFlowCaseResponse
    )
    assert (
        route(
            "/flow-reconstruction/cases/projects/{project_id}/flows/batch",
            "POST",
        )
        .response_model.model_fields["data"]
        .annotation
        == list[ReconstructedFlowCaseResponse]
    )
    assert (
        route(
            "/flow-reconstruction/cases/projects/{project_id}",
            "GET",
        )
        .response_model.model_fields["data"]
        .annotation
        == list[ReconstructedFlowCaseResponse]
    )


def test_flow_reconstruction_routes_register_expected_methods() -> None:
    route_methods = {
        (registered_route.path, method)
        for registered_route in router.routes
        if isinstance(registered_route, APIRoute)
        for method in registered_route.methods
    }

    assert route_methods == {
        (
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows/{flow_id}",
            "POST",
        ),
        (
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows",
            "POST",
        ),
        (
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows/{flow_id}/cached",
            "POST",
        ),
        (
            "/flow-reconstruction/reconstruct/projects/{project_id}/flows/cache",
            "POST",
        ),
        (
            "/flow-reconstruction/cases/projects/{project_id}/flows/{flow_id}",
            "GET",
        ),
        (
            "/flow-reconstruction/cases/projects/{project_id}/flows/batch",
            "POST",
        ),
        ("/flow-reconstruction/cases/projects/{project_id}", "GET"),
    }


@pytest.mark.asyncio
async def test_reconstruct_flow_returns_api_response_with_response_schema() -> None:
    reconstructor = FakeReconstructor()
    source_version_key = uuid4()
    reconstructor.case = make_case(source_version_key=source_version_key)

    response = await router_module.reconstruct_flow(
        project_id="project_123",
        flow_id="flow_123",
        reconstructor=reconstructor,
    )

    assert response.message == "Flow reconstructed successfully."
    assert response.data.flow_id == "flow_123"
    assert response.data.source_version_key == source_version_key
    assert isinstance(response.data, ReconstructedFlowCaseResponse)
    assert reconstructor.calls == [("reconstruct_flow", "project_123", "flow_123")]


@pytest.mark.asyncio
async def test_reconstruct_flow_returns_json_error_for_missing_evidence() -> None:
    reconstructor = FakeReconstructor()
    reconstructor.raise_missing_evidence = True

    response = await router_module.reconstruct_flow(
        project_id="project_123",
        flow_id="flow_123",
        reconstructor=reconstructor,
    )

    assert response.status_code == 404
    assert json_response_body(response) == {
        "success": False,
        "data": None,
        "message": "No runtime events found for this flow.",
    }


@pytest.mark.asyncio
async def test_reconstruct_many_flows_validates_non_empty_flow_ids() -> None:
    response = await router_module.reconstruct_many_flows(
        project_id="project_123",
        flow_ids=[],
        reconstructor=FakeReconstructor(),
    )

    assert response.status_code == 422
    assert json_response_body(response) == {
        "success": False,
        "data": None,
        "message": "flow_ids must contain at least one flow id.",
    }


@pytest.mark.asyncio
async def test_reconstruct_many_flows_returns_response_schema_list() -> None:
    reconstructor = FakeReconstructor()

    response = await router_module.reconstruct_many_flows(
        project_id="project_123",
        flow_ids=["flow_1", "flow_2"],
        reconstructor=reconstructor,
    )

    assert response.message == "2 flow(s) reconstructed successfully."
    assert [case.flow_id for case in response.data] == ["flow_1", "flow_2"]
    assert all(
        isinstance(case, ReconstructedFlowCaseResponse) for case in response.data
    )
    assert reconstructor.calls == [
        ("reconstruct_many_flows", "project_123", ["flow_1", "flow_2"])
    ]


@pytest.mark.asyncio
async def test_get_or_reconstruct_flow_uses_reconstructor_dependency() -> None:
    reconstructor = FakeReconstructor()

    response = await router_module.get_or_reconstruct_flow(
        project_id="project_123",
        flow_id="flow_123",
        reconstructor=reconstructor,
    )

    assert response.message == "Flow case fetched successfully."
    assert response.data.flow_id == "flow_123"
    assert reconstructor.calls == [
        ("get_or_reconstruct_flow", "project_123", "flow_123")
    ]


@pytest.mark.asyncio
async def test_get_or_reconstruct_many_flows_returns_response_schema_list() -> None:
    reconstructor = FakeReconstructor()

    response = await router_module.get_or_reconstruct_many_flows(
        project_id="project_123",
        flow_ids=["flow_1", "flow_2"],
        reconstructor=reconstructor,
    )

    assert response.message == "2 flow case(s) fetched."
    assert [case.flow_id for case in response.data] == ["flow_1", "flow_2"]
    assert reconstructor.calls == [
        ("get_or_reconstruct_many_flows", "project_123", ["flow_1", "flow_2"])
    ]


@pytest.mark.asyncio
async def test_get_case_by_project_and_flow_returns_404_when_missing() -> None:
    service = FakeFlowReconstructionService()
    service.case = None

    response = await router_module.get_case_by_project_and_flow(
        project_id="project_123",
        flow_id="flow_123",
        service=service,
    )

    assert response.status_code == 404
    assert json_response_body(response) == {
        "success": False,
        "data": None,
        "message": "No reconstructed case found for this project and flow.",
    }


@pytest.mark.asyncio
async def test_get_case_by_project_and_flow_returns_response_schema() -> None:
    service = FakeFlowReconstructionService()

    response = await router_module.get_case_by_project_and_flow(
        project_id="project_123",
        flow_id="flow_123",
        service=service,
    )

    assert response.message == "Flow case fetched successfully."
    assert response.data.flow_id == "flow_123"
    assert isinstance(response.data, ReconstructedFlowCaseResponse)
    assert service.calls == [
        ("get_case_by_project_and_flow", "project_123", "flow_123")
    ]


@pytest.mark.asyncio
async def test_get_cases_by_project_and_flow_ids_returns_empty_list_success() -> None:
    service = FakeFlowReconstructionService()
    service.cases = []

    response = await router_module.get_cases_by_project_and_flow_ids(
        project_id="project_123",
        flow_ids=["missing_flow"],
        service=service,
    )

    assert response.data == []
    assert response.message == "0 flow case(s) fetched."


@pytest.mark.asyncio
async def test_list_cases_by_project_id_returns_empty_list_success() -> None:
    service = FakeFlowReconstructionService()
    service.cases = []

    response = await router_module.list_cases_by_project_id(
        project_id="project_123",
        service=service,
        limit=50,
        offset=0,
    )

    assert response.data == []
    assert response.message == "0 flow case(s) fetched."
    assert service.calls == [("list_cases_by_project_id", "project_123", 50, 0)]


def test_unscoped_reconstructed_case_route_is_not_registered() -> None:
    paths = {registered_route.path for registered_route in router.routes}

    assert "/flow-reconstruction/cases/flows/{flow_id}" not in paths
