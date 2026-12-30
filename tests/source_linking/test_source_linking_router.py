import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.features.authentication.dependencies.get_current_threadline_user import (
    get_current_threadline_user,
)
from app.features.source_linking.dependencies.source_link_query_service_dep import (
    get_source_link_query_service,
)
from app.features.source_linking.repository import SourceLinkRepositoryError
from app.features.threadline_project.dependencies.project_service_dep import (
    get_threadline_project_service,
)
from app.main import app

PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000501")
OWNER_ID = uuid.UUID("00000000-0000-0000-0000-000000000509")
PUBLIC_PROJECT_ID = "project-source-linking"
CASE_ID = uuid.UUID("00000000-0000-0000-0000-000000000502")
SOURCE_LINK_ID = uuid.UUID("00000000-0000-0000-0000-000000000503")
SOURCE_VERSION_KEY = uuid.UUID("00000000-0000-0000-0000-000000000504")
SNAPSHOT_ID = uuid.UUID("00000000-0000-0000-0000-000000000505")
FILE_ID = uuid.UUID("00000000-0000-0000-0000-000000000506")
ROUTE_ID = uuid.UUID("00000000-0000-0000-0000-000000000507")
SYMBOL_ID = uuid.UUID("00000000-0000-0000-0000-000000000508")
FLOW_ID = "flow-1"
NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)


def make_source_link(*, nullable: bool = False) -> SimpleNamespace:
    snapshot = SimpleNamespace(
        id=SNAPSHOT_ID,
        project_id=PROJECT_ID,
        snapshot_hash="a" * 64,
        head_commit="b" * 40,
        is_dirty=False,
        created_at=NOW,
    )
    source_file = SimpleNamespace(
        id=FILE_ID,
        relative_path="app/api/users.py",
        file_hash="c" * 64,
        language="python",
        parse_status="parsed",
        error=None,
        source_snapshot_id=SNAPSHOT_ID,
    )
    source_route = SimpleNamespace(
        id=ROUTE_ID,
        method="GET",
        path="/users/{user_id}",
        handler="get_user",
        start_line=20,
        end_line=35,
        source_file_id=FILE_ID,
    )
    source_symbol = SimpleNamespace(
        id=SYMBOL_ID,
        symbol_type="function",
        name="get_user",
        qualified_name="app.api.users.get_user",
        start_line=21,
        end_line=34,
        source_file_id=FILE_ID,
    )
    return SimpleNamespace(
        id=SOURCE_LINK_ID,
        project_id=PROJECT_ID,
        reconstructed_flow_case_id=CASE_ID,
        source_version_key=None if nullable else SOURCE_VERSION_KEY,
        source_snapshot_id=None if nullable else SNAPSHOT_ID,
        status="missing_key" if nullable else "matched",
        matched_source_file_id=None if nullable else FILE_ID,
        matched_source_route_id=None if nullable else ROUTE_ID,
        matched_source_symbol_id=None if nullable else SYMBOL_ID,
        start_line=None if nullable else 21,
        end_line=None if nullable else 34,
        runtime_clues={"http_method": "GET", "http_route": "/users/{user_id}"},
        clues_used=[] if nullable else ["http_route", "http_method"],
        candidates=[]
        if nullable
        else [
            {
                "source_file_id": str(FILE_ID),
                "source_route_id": str(ROUTE_ID),
                "source_symbol_id": str(SYMBOL_ID),
            }
        ],
        source_snapshot=None if nullable else snapshot,
        matched_source_file=None if nullable else source_file,
        matched_source_route=None if nullable else source_route,
        matched_source_symbol=None if nullable else source_symbol,
        created_at=NOW,
        updated_at=NOW,
    )


def get_with_service(
    service: SimpleNamespace,
    *,
    path: str | None = None,
    resolved_project_id: uuid.UUID | None = PROJECT_ID,
):
    app.dependency_overrides[get_source_link_query_service] = lambda: service
    app.dependency_overrides[get_current_threadline_user] = lambda: SimpleNamespace(
        id=OWNER_ID
    )
    project_service = SimpleNamespace(
        get_project_by_id=AsyncMock(
            return_value=(
                SimpleNamespace(id=resolved_project_id)
                if resolved_project_id is not None
                else None
            )
        )
    )
    app.dependency_overrides[get_threadline_project_service] = lambda: project_service
    try:
        response = TestClient(app).get(
            path
            or f"/api/v1/source-linking/projects/{PUBLIC_PROJECT_ID}/flows/{FLOW_ID}"
        )
    finally:
        app.dependency_overrides.clear()
    return response, project_service


def test_get_source_link_returns_persisted_link_with_nested_source_details() -> None:
    source_link = make_source_link()
    service = SimpleNamespace(
        get_by_project_and_flow_id=AsyncMock(return_value=source_link)
    )

    response, project_service = get_with_service(service)

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "data": {
            "id": str(SOURCE_LINK_ID),
            "project_id": str(PROJECT_ID),
            "reconstructed_flow_case_id": str(CASE_ID),
            "source_version_key": str(SOURCE_VERSION_KEY),
            "source_snapshot_id": str(SNAPSHOT_ID),
            "status": "matched",
            "matched_source_file_id": str(FILE_ID),
            "matched_source_route_id": str(ROUTE_ID),
            "matched_source_symbol_id": str(SYMBOL_ID),
            "start_line": 21,
            "end_line": 34,
            "runtime_clues": {
                "http_method": "GET",
                "http_route": "/users/{user_id}",
            },
            "clues_used": ["http_route", "http_method"],
            "candidates": [
                {
                    "source_file_id": str(FILE_ID),
                    "source_route_id": str(ROUTE_ID),
                    "source_symbol_id": str(SYMBOL_ID),
                }
            ],
            "source_snapshot": {
                "id": str(SNAPSHOT_ID),
                "project_id": str(PROJECT_ID),
                "snapshot_hash": "a" * 64,
                "head_commit": "b" * 40,
                "is_dirty": False,
                "created_at": NOW.isoformat().replace("+00:00", "Z"),
            },
            "matched_source_file": {
                "id": str(FILE_ID),
                "relative_path": "app/api/users.py",
                "file_hash": "c" * 64,
                "language": "python",
                "parse_status": "parsed",
                "error": None,
                "source_snapshot_id": str(SNAPSHOT_ID),
            },
            "matched_source_route": {
                "id": str(ROUTE_ID),
                "method": "GET",
                "path": "/users/{user_id}",
                "handler": "get_user",
                "start_line": 20,
                "end_line": 35,
                "source_file_id": str(FILE_ID),
            },
            "matched_source_symbol": {
                "id": str(SYMBOL_ID),
                "symbol_type": "function",
                "name": "get_user",
                "qualified_name": "app.api.users.get_user",
                "start_line": 21,
                "end_line": 34,
                "source_file_id": str(FILE_ID),
            },
            "created_at": NOW.isoformat().replace("+00:00", "Z"),
            "updated_at": NOW.isoformat().replace("+00:00", "Z"),
        },
        "message": "Source link retrieved",
    }
    service.get_by_project_and_flow_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )
    project_service.get_project_by_id.assert_awaited_once_with(
        PUBLIC_PROJECT_ID,
        owner_id=OWNER_ID,
    )


def test_get_source_link_serializes_nullable_relationships() -> None:
    service = SimpleNamespace(
        get_by_project_and_flow_id=AsyncMock(
            return_value=make_source_link(nullable=True)
        )
    )

    response, _ = get_with_service(service)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["source_version_key"] is None
    assert data["source_snapshot_id"] is None
    assert data["matched_source_file_id"] is None
    assert data["matched_source_route_id"] is None
    assert data["matched_source_symbol_id"] is None
    assert data["start_line"] is None
    assert data["end_line"] is None
    assert data["source_snapshot"] is None
    assert data["matched_source_file"] is None
    assert data["matched_source_route"] is None
    assert data["matched_source_symbol"] is None


def test_get_source_link_returns_404_when_link_does_not_exist() -> None:
    service = SimpleNamespace(get_by_project_and_flow_id=AsyncMock(return_value=None))

    response, _ = get_with_service(service)

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Source link not found for this project and flow"
    }


def test_get_source_link_returns_500_for_repository_failure() -> None:
    service = SimpleNamespace(
        get_by_project_and_flow_id=AsyncMock(
            side_effect=SourceLinkRepositoryError("database unavailable")
        )
    )

    response, _ = get_with_service(service)

    assert response.status_code == 500
    assert response.json() == {"detail": "Failed to retrieve source link"}


def test_get_source_link_returns_404_for_nonexistent_public_project() -> None:
    service = SimpleNamespace(get_by_project_and_flow_id=AsyncMock())

    response, project_service = get_with_service(
        service,
        path=f"/api/v1/source-linking/projects/missing-project/flows/{FLOW_ID}",
        resolved_project_id=None,
    )

    assert response.status_code == 404
    project_service.get_project_by_id.assert_awaited_once_with(
        "missing-project",
        owner_id=OWNER_ID,
    )
    service.get_by_project_and_flow_id.assert_not_awaited()


def test_get_source_link_hides_foreign_owned_public_project_as_404() -> None:
    service = SimpleNamespace(get_by_project_and_flow_id=AsyncMock())

    response, project_service = get_with_service(
        service,
        path=f"/api/v1/source-linking/projects/foreign-project/flows/{FLOW_ID}",
        resolved_project_id=None,
    )

    assert response.status_code == 404
    project_service.get_project_by_id.assert_awaited_once_with(
        "foreign-project",
        owner_id=OWNER_ID,
    )
    service.get_by_project_and_flow_id.assert_not_awaited()


def test_get_source_link_empty_flow_path_is_not_routed() -> None:
    service = SimpleNamespace(get_by_project_and_flow_id=AsyncMock())

    response, _ = get_with_service(
        service,
        path=f"/api/v1/source-linking/projects/{PUBLIC_PROJECT_ID}/flows/",
    )

    assert response.status_code == 404
    service.get_by_project_and_flow_id.assert_not_awaited()
