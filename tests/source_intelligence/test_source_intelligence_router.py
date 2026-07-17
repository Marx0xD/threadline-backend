from fastapi.routing import APIRoute

from app.features.source_intelligence.router import router
from app.features.source_intelligence.schemas import (
    SourceSnapshotResponse,
    SourceSnapshotUploadResponse,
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
        == SourceSnapshotUploadResponse
    )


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
