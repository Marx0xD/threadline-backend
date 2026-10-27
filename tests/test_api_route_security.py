import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient

from app.features.authentication.dependencies.get_current_threadline_user import (
    get_current_threadline_user,
)
from app.features.authentication.dependencies.get_current_user import (
    get_current_user,
    oauth2_scheme,
)
from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    get_internal_flow_project_id,
)
from app.features.indexing_retrieval.dependencies.get_retrieval_service import (
    get_retrieval_service,
)
from app.features.ingestion.dependencies.ingestion_service_dep import (
    get_ingestion_service,
)
from app.features.ingestion.schemas import SidecarAckResponse
from app.features.source_intelligence.dependency.source_snapshot_ingestion_workflow_dep import (
    get_source_snapshot_ingestion_workflow,
)
from app.features.source_intelligence.schemas import (
    SourceSnapshotBatchUploadResponse,
)
from app.features.source_intelligence.service import (
    InvalidSourceSnapshotIngestionKeyError,
)
from app.features.source_retrieval.dependencies import get_source_client_project_id
from app.features.threadline_project.dependencies.ingestion_key_auth import (
    require_http_ingestion_key,
)
from app.features.threadline_project.dependencies.project_ownership_dep import (
    get_owned_internal_project_id,
)
from app.features.threadline_project.dependencies.project_service_dep import (
    get_threadline_project_service,
)
from app.main import app


PUBLIC = "public"
VALID_SESSION = "valid-session"
RUNTIME_INGESTION_KEY = "runtime-ingestion-key"
HEADER_INGESTION_KEY = "header-ingestion-key"
AUTHENTICATED = "authenticated"
OWNER_PUBLIC_ID = "owner-public-id"
OWNER_INTERNAL_ID = "owner-internal-id"


ROUTE_POLICY = {
    ("POST", "/api/v1/ingest/"): RUNTIME_INGESTION_KEY,
    ("GET", "/api/v1/runtime-evidence/projects/{project_id}/recent"): (OWNER_PUBLIC_ID),
    (
        "GET",
        "/api/v1/runtime-evidence/projects/{project_id}/flows/{flow_id}/events",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/runtime-evidence/projects/{project_id}/correlations/"
        "{correlation_id}/events",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/runtime-evidence/projects/{project_id}/errors/{flow_id}/events",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/source-intelligence/projects/{project_id}/snapshots/{snapshot_hash}",
    ): OWNER_INTERNAL_ID,
    ("POST", "/api/v1/source-intelligence/snapshots"): HEADER_INGESTION_KEY,
    (
        "GET",
        "/api/v1/source-linking/projects/{project_id}/flows/{flow_id}",
    ): OWNER_INTERNAL_ID,
    ("POST", "/api/v1/threadline-projects/"): AUTHENTICATED,
    ("GET", "/api/v1/threadline-projects/"): AUTHENTICATED,
    ("GET", "/api/v1/threadline-projects/{project_id}"): OWNER_PUBLIC_ID,
    ("PATCH", "/api/v1/threadline-projects/{project_id}"): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/threadline-projects/{project_id}/ingestion-key/rotate",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/{project_id}/flows/{flow_id}",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/{project_id}/flows",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/{project_id}/flows/"
        "{flow_id}/cached",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/{project_id}/flows/cache",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/flow-reconstruction/cases/projects/{project_id}/flows/{flow_id}",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/flow-reconstruction/cases/projects/{project_id}/flows/batch",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/flow-reconstruction/cases/projects/{project_id}",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/flow-diagnostics/projects/{project_id}/flows/{flow_id}",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/flow-diagnostics/projects/{project_id}/flows/{flow_id}/latest",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/flow-diagnostics/projects/{project_id}/reports/{report_id}",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/flow-diagnostics/projects/{project_id}/flows/{flow_id}/reports",
    ): OWNER_PUBLIC_ID,
    (
        "GET",
        "/api/v1/flow-diagnostics/projects/{project_id}/reports",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/indexing-retrieval/projects/{project_id}/search",
    ): OWNER_PUBLIC_ID,
    (
        "POST",
        "/api/v1/ai/projects/{project_id}/flows/{flow_id}/reports/"
        "{diagnostic_report_id}/analyze",
    ): OWNER_INTERNAL_ID,
    ("GET", "/api/v1/auth/me"): AUTHENTICATED,
    ("POST", "/api/v1/auth/register"): PUBLIC,
    ("POST", "/api/v1/auth/logout"): VALID_SESSION,
}


DOCUMENTATION_PATHS = {
    "/openapi.json",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
}


PROTECTED_POLICIES = {AUTHENTICATED, OWNER_PUBLIC_ID, OWNER_INTERNAL_ID}
SHARED_PUBLIC_OWNER_PATHS = {
    path
    for method, path in ROUTE_POLICY
    if ROUTE_POLICY[(method, path)] == OWNER_PUBLIC_ID
    and not path.startswith("/api/v1/threadline-projects/")
}
INTERNAL_OWNER_PATHS = {
    path
    for method, path in ROUTE_POLICY
    if ROUTE_POLICY[(method, path)] == OWNER_INTERNAL_ID
}


def dependency_calls(dependant) -> list[object]:
    calls: list[object] = []
    for dependency in dependant.dependencies:
        calls.append(dependency.call)
        calls.extend(dependency_calls(dependency))
    return calls


def api_route(method: str, path: str) -> APIRoute:
    for route in app.routes:
        if (
            isinstance(route, APIRoute)
            and route.path == path
            and method in route.methods
        ):
            return route
    raise AssertionError(f"Missing registered route: {method} {path}")


def source_batch_payload() -> dict[str, object]:
    return {
        "snapshots": [
            {
                "source_version_key": str(uuid4()),
                "snapshot_hash": "a" * 64,
                "head_commit": None,
                "is_dirty": False,
                "files": [],
            }
        ]
    }


def test_route_policy_inventory_accounts_for_every_registered_api_route() -> None:
    registered_http_routes = {
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    registered_websocket_routes = {
        route.path for route in app.routes if isinstance(route, APIWebSocketRoute)
    }
    registered_documentation_routes = {
        (method, route.path)
        for route in app.routes
        if not isinstance(route, (APIRoute, APIWebSocketRoute))
        for method in route.methods
    }

    assert registered_http_routes == set(ROUTE_POLICY)
    assert registered_websocket_routes == {"/api/v1/source-retrieval/ws"}
    assert registered_documentation_routes == {
        (method, path)
        for path in DOCUMENTATION_PATHS
        for method in {"GET", "HEAD"}
    }


def test_every_human_route_has_jwt_and_local_identity_dependencies() -> None:
    for (method, path), policy in ROUTE_POLICY.items():
        if policy not in PROTECTED_POLICIES:
            continue

        calls = dependency_calls(api_route(method, path).dependant)
        assert get_current_user in calls, f"{method} {path} lacks JWT authentication"
        assert oauth2_scheme in calls, f"{method} {path} lacks OAuth2 security"
        assert get_current_threadline_user in calls, (
            f"{method} {path} lacks local identity resolution"
        )


def test_every_project_data_route_uses_the_expected_ownership_dependency() -> None:
    for (method, path), policy in ROUTE_POLICY.items():
        calls = dependency_calls(api_route(method, path).dependant)
        if path in SHARED_PUBLIC_OWNER_PATHS:
            assert get_internal_flow_project_id in calls, f"{method} {path}"
        elif path in INTERNAL_OWNER_PATHS:
            assert get_owned_internal_project_id in calls, f"{method} {path}"


def test_machine_and_public_routes_use_only_their_intended_boundary() -> None:
    registration_calls = dependency_calls(
        api_route("POST", "/api/v1/auth/register").dependant
    )
    logout_calls = dependency_calls(api_route("POST", "/api/v1/auth/logout").dependant)
    source_ingestion_calls = dependency_calls(
        api_route("POST", "/api/v1/source-intelligence/snapshots").dependant
    )
    websocket = next(
        route
        for route in app.routes
        if isinstance(route, APIWebSocketRoute)
        and route.path == "/api/v1/source-retrieval/ws"
    )

    assert get_current_user not in registration_calls
    assert get_current_user not in logout_calls
    assert require_http_ingestion_key in source_ingestion_calls
    assert get_current_user not in source_ingestion_calls
    assert get_source_client_project_id in dependency_calls(websocket.dependant)


@pytest.mark.parametrize(
    "path",
    ["/docs", "/openapi.json", "/redoc", "/docs/oauth2-redirect"],
)
def test_documentation_endpoints_are_public(path: str) -> None:
    response = TestClient(app).get(path)

    assert response.status_code == 200


def test_openapi_is_importable_and_declares_route_security() -> None:
    response = TestClient(app).get("/openapi.json")
    specification = json.loads(json.dumps(response.json()))

    assert response.status_code == 200
    assert specification["openapi"].startswith("3.")
    assert set(specification["paths"]) == {path for _, path in ROUTE_POLICY}

    schemes = specification["components"]["securitySchemes"]
    assert schemes["OAuth2AuthorizationCodeBearer"]["type"] == "oauth2"
    assert schemes["ThreadlineIngestionKey"] == {
        "type": "apiKey",
        "description": "Project-scoped ingestion key issued by Threadline.",
        "in": "header",
        "name": "X-Threadline-Ingestion-Key",
    }

    for (method, path), policy in ROUTE_POLICY.items():
        operation = specification["paths"][path][method.lower()]
        security = operation.get("security", [])
        if policy in PROTECTED_POLICIES:
            assert {"OAuth2AuthorizationCodeBearer": []} in security, (
                f"{method} {path} lacks its OpenAPI OAuth2 requirement"
            )
        elif policy == HEADER_INGESTION_KEY:
            assert {"ThreadlineIngestionKey": []} in security
        else:
            assert security == [], f"{method} {path} has unintended security metadata"


UNAUTHENTICATED_REQUESTS = [
    ("GET", "/api/v1/auth/me", None),
    ("POST", "/api/v1/threadline-projects/", {"project_name": "Project"}),
    ("GET", "/api/v1/threadline-projects/", None),
    ("GET", "/api/v1/threadline-projects/project", None),
    ("PATCH", "/api/v1/threadline-projects/project", {"project_name": "Renamed"}),
    (
        "POST",
        "/api/v1/threadline-projects/project/ingestion-key/rotate",
        None,
    ),
    ("GET", "/api/v1/runtime-evidence/projects/project/recent", None),
    (
        "GET",
        "/api/v1/runtime-evidence/projects/project/flows/flow/events",
        None,
    ),
    (
        "GET",
        "/api/v1/runtime-evidence/projects/project/correlations/correlation/events",
        None,
    ),
    (
        "GET",
        "/api/v1/runtime-evidence/projects/project/errors/flow/events",
        None,
    ),
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/project/flows/flow",
        None,
    ),
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/project/flows",
        {"flow_ids": ["flow"]},
    ),
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/project/flows/flow/cached",
        None,
    ),
    (
        "POST",
        "/api/v1/flow-reconstruction/reconstruct/projects/project/flows/cache",
        {"flow_ids": ["flow"]},
    ),
    (
        "GET",
        "/api/v1/flow-reconstruction/cases/projects/project/flows/flow",
        None,
    ),
    (
        "POST",
        "/api/v1/flow-reconstruction/cases/projects/project/flows/batch",
        {"flow_ids": ["flow"]},
    ),
    (
        "GET",
        "/api/v1/flow-reconstruction/cases/projects/project",
        None,
    ),
    (
        "POST",
        "/api/v1/flow-diagnostics/projects/project/flows/flow",
        None,
    ),
    (
        "GET",
        "/api/v1/flow-diagnostics/projects/project/flows/flow/latest",
        None,
    ),
    (
        "GET",
        f"/api/v1/flow-diagnostics/projects/project/reports/{uuid4()}",
        None,
    ),
    (
        "GET",
        "/api/v1/flow-diagnostics/projects/project/flows/flow/reports",
        None,
    ),
    ("GET", "/api/v1/flow-diagnostics/projects/project/reports", None),
    (
        "POST",
        "/api/v1/indexing-retrieval/projects/project/search",
        {"query": "failure", "top_k": 5},
    ),
    (
        "GET",
        f"/api/v1/source-intelligence/projects/{uuid4()}/snapshots/{'a' * 64}",
        None,
    ),
    (
        "GET",
        f"/api/v1/source-linking/projects/{uuid4()}/flows/flow",
        None,
    ),
    (
        "POST",
        f"/api/v1/ai/projects/{uuid4()}/flows/flow/reports/{uuid4()}/analyze",
        None,
    ),
]


@pytest.mark.parametrize(("method", "path", "payload"), UNAUTHENTICATED_REQUESTS)
def test_every_human_api_rejects_missing_bearer_credentials(
    method: str,
    path: str,
    payload: dict[str, object] | None,
) -> None:
    kwargs = {"json": payload} if payload is not None else {}
    response = TestClient(app).request(method, path, **kwargs)

    assert response.status_code == 401, f"{method} {path}: {response.text}"
    assert response.headers["www-authenticate"] == "Bearer"


def test_source_ingestion_rejects_a_missing_key_before_building_workflow() -> None:
    def must_not_build_workflow():
        raise AssertionError("ingestion workflow resolved before key authentication")

    app.dependency_overrides[get_source_snapshot_ingestion_workflow] = (
        must_not_build_workflow
    )
    try:
        response = TestClient(app).post(
            "/api/v1/source-intelligence/snapshots",
            json=source_batch_payload(),
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401


def test_source_ingestion_accepts_a_valid_key_without_a_human_jwt() -> None:
    response_data = SourceSnapshotBatchUploadResponse(results=[])
    workflow = SimpleNamespace(
        ingest_snapshot_metadata_batch=AsyncMock(return_value=response_data)
    )
    app.dependency_overrides[get_source_snapshot_ingestion_workflow] = lambda: workflow
    try:
        response = TestClient(app).post(
            "/api/v1/source-intelligence/snapshots",
            headers={"X-Threadline-Ingestion-Key": "tl_live_source_key"},
            json=source_batch_payload(),
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    workflow.ingest_snapshot_metadata_batch.assert_awaited_once()
    assert (
        workflow.ingest_snapshot_metadata_batch.await_args.kwargs["raw_ingestion_key"]
        == "tl_live_source_key"
    )


def test_source_ingestion_rejects_an_invalid_key() -> None:
    workflow = SimpleNamespace(
        ingest_snapshot_metadata_batch=AsyncMock(
            side_effect=InvalidSourceSnapshotIngestionKeyError("invalid")
        )
    )
    app.dependency_overrides[get_source_snapshot_ingestion_workflow] = lambda: workflow
    try:
        response = TestClient(app).post(
            "/api/v1/source-intelligence/snapshots",
            headers={"X-Threadline-Ingestion-Key": "invalid"},
            json=source_batch_payload(),
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401


def test_runtime_ingestion_uses_its_project_key_without_requiring_a_jwt() -> None:
    service = SimpleNamespace(
        ingest_batch=AsyncMock(
            return_value=SidecarAckResponse(
                accepted=True,
                received_count=0,
            )
        )
    )
    app.dependency_overrides[get_ingestion_service] = lambda: service
    try:
        response = TestClient(app).post(
            "/api/v1/ingest/",
            json={"project_key": "tl_live_runtime_key", "events": []},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    service.ingest_batch.assert_awaited_once()
    assert service.ingest_batch.await_args.kwargs["payload"].project_key == (
        "tl_live_runtime_key"
    )


@pytest.mark.parametrize(
    ("method", "path", "payload", "identifier_kind"),
    [
        (
            "GET",
            "/api/v1/runtime-evidence/projects/project-b/flows/flow/events",
            None,
            "public",
        ),
        (
            "POST",
            "/api/v1/flow-reconstruction/reconstruct/projects/project-b/flows/flow",
            None,
            "public",
        ),
        (
            "GET",
            f"/api/v1/flow-diagnostics/projects/project-b/reports/{uuid4()}",
            None,
            "public",
        ),
        (
            "POST",
            "/api/v1/indexing-retrieval/projects/project-b/search",
            {"query": "failure", "top_k": 5},
            "public",
        ),
        (
            "GET",
            f"/api/v1/source-intelligence/projects/{uuid4()}/snapshots/{'a' * 64}",
            None,
            "internal",
        ),
        (
            "GET",
            f"/api/v1/source-linking/projects/{uuid4()}/flows/flow",
            None,
            "internal",
        ),
        (
            "POST",
            f"/api/v1/ai/projects/{uuid4()}/flows/flow/reports/{uuid4()}/analyze",
            None,
            "internal",
        ),
    ],
)
def test_cross_project_data_access_is_hidden_before_business_execution(
    method: str,
    path: str,
    payload: dict[str, object] | None,
    identifier_kind: str,
) -> None:
    owner_id = uuid4()
    project_service = SimpleNamespace(
        get_project_by_id=AsyncMock(return_value=None),
        get_project_by_internal_id=AsyncMock(return_value=None),
    )

    def must_not_build_retrieval_service():
        raise AssertionError("retrieval service resolved before ownership")

    app.dependency_overrides[get_current_threadline_user] = lambda: SimpleNamespace(
        id=owner_id
    )
    app.dependency_overrides[get_threadline_project_service] = lambda: project_service
    app.dependency_overrides[get_retrieval_service] = must_not_build_retrieval_service
    try:
        kwargs = {"json": payload} if payload is not None else {}
        response = TestClient(app).request(method, path, **kwargs)
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    if identifier_kind == "public":
        project_service.get_project_by_id.assert_awaited_once()
        assert (
            project_service.get_project_by_id.await_args.kwargs["owner_id"] == owner_id
        )
        project_service.get_project_by_internal_id.assert_not_awaited()
    else:
        project_service.get_project_by_internal_id.assert_awaited_once()
        assert (
            project_service.get_project_by_internal_id.await_args.kwargs["owner_id"]
            == owner_id
        )
        project_service.get_project_by_id.assert_not_awaited()


def test_ingestion_key_cannot_be_used_as_a_human_bearer_token() -> None:
    response = TestClient(app).get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer tl_live_not_a_jwt"},
    )

    assert response.status_code == 401


def test_policy_covers_both_public_and_internal_project_identifiers() -> None:
    public_owner_routes = {
        route for route, policy in ROUTE_POLICY.items() if policy == OWNER_PUBLIC_ID
    }
    internal_owner_routes = {
        route for route, policy in ROUTE_POLICY.items() if policy == OWNER_INTERNAL_ID
    }

    assert public_owner_routes
    assert internal_owner_routes
