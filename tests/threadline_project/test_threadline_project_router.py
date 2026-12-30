from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.features.authentication.dependencies.get_current_threadline_user import (
    get_current_threadline_user,
)
from app.features.threadline_project.dependencies.project_service_dep import (
    get_threadline_project_service,
)
from app.features.threadline_project.router import router
from app.features.threadline_project.schema import (
    ProjectCreateServiceResult,
    ProjectCreatedResponse,
    ProjectResponse,
    RotateIngestionKeyServiceResult,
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


def test_threadline_project_routes_have_response_contracts() -> None:
    assert (
        _route("/threadline-projects/", "POST")
        .response_model.model_fields["data"]
        .annotation
        == ProjectCreatedResponse
    )
    assert (
        _route("/threadline-projects/", "GET")
        .response_model.model_fields["data"]
        .annotation
        == list[ProjectResponse]
    )
    assert (
        _route("/threadline-projects/{project_id}", "GET")
        .response_model.model_fields["data"]
        .annotation
        == ProjectResponse
    )
    assert (
        _route("/threadline-projects/{project_id}", "PATCH")
        .response_model.model_fields["data"]
        .annotation
        == ProjectResponse
    )
    assert (
        _route("/threadline-projects/{project_id}/ingestion-key/rotate", "POST")
        .response_model.model_fields["data"]
        .annotation
        == RotateIngestionKeyServiceResult
    )


def test_threadline_project_routes_register_expected_methods() -> None:
    route_methods = {
        (route.path, method)
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }

    assert route_methods == {
        ("/threadline-projects/", "POST"),
        ("/threadline-projects/", "GET"),
        ("/threadline-projects/{project_id}", "GET"),
        ("/threadline-projects/{project_id}", "PATCH"),
        ("/threadline-projects/{project_id}/ingestion-key/rotate", "POST"),
    }


def project_app(service=None, owner_id=None) -> FastAPI:
    application = FastAPI()
    application.include_router(router, prefix="/api/v1")
    if service is not None:
        application.dependency_overrides[get_threadline_project_service] = lambda: (
            service
        )
    if owner_id is not None:
        application.dependency_overrides[get_current_threadline_user] = lambda: (
            SimpleNamespace(id=owner_id)
        )
    return application


def project_record(*, owner_id):
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=uuid4(),
        project_id="public-project-id",
        project_name="Payments API",
        owner_id=owner_id,
        created_at=now,
        updated_at=now,
    )


def test_project_creation_requires_authentication() -> None:
    service = SimpleNamespace(create_project=AsyncMock())

    response = TestClient(project_app(service)).post(
        "/api/v1/threadline-projects/",
        json={"project_name": "Payments API"},
    )

    assert response.status_code == 401
    service.create_project.assert_not_awaited()


def test_authenticated_project_creation_assigns_current_owner() -> None:
    owner_id = uuid4()
    project = project_record(owner_id=owner_id)
    service = SimpleNamespace(
        create_project=AsyncMock(
            return_value=ProjectCreateServiceResult(
                project=project,
                ingestion_key="tl_live_raw-key",
                key_prefix="tl_live_raw-key"[:16],
            )
        )
    )

    response = TestClient(project_app(service, owner_id)).post(
        "/api/v1/threadline-projects/",
        json={"project_name": "Payments API"},
    )

    assert response.status_code == 201
    service.create_project.assert_awaited_once()
    assert service.create_project.await_args.kwargs["owner_id"] == owner_id
    assert response.json()["data"]["project"]["project_id"] == "public-project-id"


def test_project_listing_is_scoped_to_current_owner() -> None:
    owner_id = uuid4()
    service = SimpleNamespace(
        get_projects=AsyncMock(return_value=[project_record(owner_id=owner_id)])
    )

    response = TestClient(project_app(service, owner_id)).get(
        "/api/v1/threadline-projects/"
    )

    assert response.status_code == 200
    service.get_projects.assert_awaited_once_with(owner_id=owner_id)


def test_foreign_or_null_owned_project_is_hidden_as_404() -> None:
    owner_id = uuid4()
    service = SimpleNamespace(get_project_by_id=AsyncMock(return_value=None))

    response = TestClient(project_app(service, owner_id)).get(
        "/api/v1/threadline-projects/guessed-project-id"
    )

    assert response.status_code == 404
    service.get_project_by_id.assert_awaited_once_with(
        "guessed-project-id",
        owner_id=owner_id,
    )


def test_ingestion_key_rotation_is_scoped_to_current_owner() -> None:
    owner_id = uuid4()
    service = SimpleNamespace(
        rotate_ingestion_key=AsyncMock(
            return_value=RotateIngestionKeyServiceResult(
                ingestion_key="tl_live_rotated-key",
                key_prefix="tl_live_rotated-key"[:16],
            )
        )
    )

    response = TestClient(project_app(service, owner_id)).post(
        "/api/v1/threadline-projects/public-project-id/ingestion-key/rotate"
    )

    assert response.status_code == 200
    service.rotate_ingestion_key.assert_awaited_once_with(
        project_id="public-project-id",
        owner_id=owner_id,
    )


def test_non_owner_cannot_rotate_an_ingestion_key() -> None:
    service = SimpleNamespace(rotate_ingestion_key=AsyncMock(return_value=None))

    response = TestClient(project_app(service, uuid4())).post(
        "/api/v1/threadline-projects/another-users-project/ingestion-key/rotate"
    )

    assert response.status_code == 404
