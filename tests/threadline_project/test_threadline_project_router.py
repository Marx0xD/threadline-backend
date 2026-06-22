from fastapi.routing import APIRoute

from app.features.threadline_project.router import router
from app.features.threadline_project.schema import (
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
