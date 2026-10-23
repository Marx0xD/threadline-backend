from fastapi.routing import APIRoute, APIWebSocketRoute

from app.features.authentication.dependencies.get_current_threadline_user import (
    get_current_threadline_user,
)
from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    get_internal_flow_project_id,
)
from app.features.source_retrieval.dependencies import get_source_client_project_id
from app.features.threadline_project.dependencies.project_ownership_dep import (
    get_owned_internal_project_id,
)
from app.main import app


def dependency_calls(dependant) -> set[object]:
    calls: set[object] = set()
    for dependency in dependant.dependencies:
        calls.add(dependency.call)
        calls.update(dependency_calls(dependency))
    return calls


def test_every_human_project_data_route_has_an_ownership_boundary() -> None:
    project_routes = [
        route
        for route in app.routes
        if isinstance(route, APIRoute)
        and "{project_id}" in route.path
        and not route.path.startswith("/api/v1/threadline-projects/")
    ]

    assert project_routes
    for route in project_routes:
        calls = dependency_calls(route.dependant)
        assert calls.intersection(
            {get_internal_flow_project_id, get_owned_internal_project_id}
        ), route.path


def test_project_management_routes_require_a_local_authenticated_user() -> None:
    routes = [
        route
        for route in app.routes
        if isinstance(route, APIRoute)
        and route.path.startswith("/api/v1/threadline-projects")
    ]

    assert routes
    for route in routes:
        assert get_current_threadline_user in dependency_calls(route.dependant)


def test_source_retrieval_websocket_uses_ingestion_key_authentication() -> None:
    route = next(
        route
        for route in app.routes
        if isinstance(route, APIWebSocketRoute)
        and route.path == "/api/v1/source-retrieval/ws"
    )

    assert get_source_client_project_id in dependency_calls(route.dependant)
