import uuid
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authentication.model import ThreadlineUser
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
)
from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import (
    SourceLinkConstraintError,
    SourceLinkRepository,
    SourceLinkRepositoryError,
)
from app.features.threadline_project.models import ThreadlineProject
from app.features.threadline_project.repository import (
    ThreadlineProjectRepository,
)
from app.features.threadline_project.schema import ProjectCreateRequest


async def _create_project_and_reconstructed_case(
    db_session: AsyncSession,
) -> tuple[ThreadlineProject, ReconstructedFlowCase]:
    project_repository = ThreadlineProjectRepository(db_session)
    owner = ThreadlineUser(keycloak_subject=str(uuid.uuid4()))
    db_session.add(owner)
    await db_session.flush()

    project = await project_repository.create_project(
        ProjectCreateRequest(
            project_name=f"Source link repository test {uuid.uuid4()}",
        ),
        owner_id=owner.id,
    )

    reconstructed_case = await _create_reconstructed_case(
        db_session,
        project_id=project.id,
    )

    return project, reconstructed_case


async def _create_reconstructed_case(
    db_session: AsyncSession,
    *,
    project_id: uuid.UUID,
    flow_id: str | None = None,
) -> ReconstructedFlowCase:
    reconstructed_case_repository = ReconstructedFlowCaseRepository(db_session)

    reconstructed_case = await reconstructed_case_repository.persist_case(
        project_id=project_id,
        flow_id=flow_id or f"test-flow-{uuid.uuid4()}",
        service_name="test-service",
        environment="test",
        terminal_state="completed",
        started_at=None,
        completed_at=None,
        duration_ms=None,
        http_method="GET",
        http_route="/test",
        http_status_code=200,
        has_error=False,
        error_count=0,
        db_query_count=0,
        db_duration_ms=0,
        reconstruction_version=1,
        evidence_event_count=1,
        evidence_hash="a" * 64,
        case_file={},
        case_metadata={},
        source_version_key=None,
    )

    return reconstructed_case


async def _insert_source_link(
    db_session: AsyncSession,
    *,
    project_id: uuid.UUID,
    reconstructed_case_id: uuid.UUID,
    source_version_key: uuid.UUID | None,
    status: str,
) -> SourceLink:
    source_link = SourceLink(
        project_id=project_id,
        reconstructed_flow_case_id=reconstructed_case_id,
        source_version_key=source_version_key,
        source_snapshot_id=None,
        status=status,
        matched_source_file_id=None,
        matched_source_route_id=None,
        matched_source_symbol_id=None,
        start_line=None,
        end_line=None,
        runtime_clues={},
        clues_used=[],
        candidates=[],
    )
    db_session.add(source_link)
    await db_session.flush()
    return source_link


async def _create_source_link(
    db_session: AsyncSession,
) -> SourceLink:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )

    source_link = SourceLink(
        project_id=project.id,
        reconstructed_flow_case_id=reconstructed_case.id,
        source_version_key=None,
        source_snapshot_id=None,
        status="missing_key",
        matched_source_file_id=None,
        matched_source_route_id=None,
        matched_source_symbol_id=None,
        start_line=None,
        end_line=None,
        runtime_clues={},
        clues_used=[],
        candidates=[],
    )

    db_session.add(source_link)
    await db_session.flush()
    await db_session.refresh(source_link)

    return source_link


async def _create_source_graph(
    db_session: AsyncSession,
    *,
    project_id: uuid.UUID,
) -> tuple[SourceSnapshot, SourceFile, SourceRoute, SourceSymbol]:
    snapshot = SourceSnapshot(
        project_id=project_id,
        snapshot_hash=uuid.uuid4().hex,
        head_commit=None,
        is_dirty=False,
    )
    db_session.add(snapshot)
    await db_session.flush()

    source_file = SourceFile(
        source_snapshot_id=snapshot.id,
        relative_path=f"app/api/{uuid.uuid4()}.py",
        file_hash=uuid.uuid4().hex,
        language="python",
        parse_status="parsed",
        error=None,
    )
    db_session.add(source_file)
    await db_session.flush()

    source_route = SourceRoute(
        source_file_id=source_file.id,
        method="GET",
        path="/test",
        handler="get_test",
        start_line=20,
        end_line=35,
    )
    source_symbol = SourceSymbol(
        source_file_id=source_file.id,
        symbol_type="function",
        name="get_test",
        qualified_name="app.api.test.get_test",
        start_line=21,
        end_line=34,
    )
    db_session.add_all([source_route, source_symbol])
    await db_session.flush()

    return snapshot, source_file, source_route, source_symbol


def _source_link_values(
    *,
    project_id: uuid.UUID,
    **overrides: Any,
) -> dict[str, Any]:
    values: dict[str, Any] = {
        "project_id": project_id,
        "source_version_key": None,
        "source_snapshot_id": None,
        "status": "missing_key",
        "matched_source_file_id": None,
        "matched_source_route_id": None,
        "matched_source_symbol_id": None,
        "start_line": None,
        "end_line": None,
        "runtime_clues": {},
        "clues_used": [],
        "candidates": [],
    }
    values.update(overrides)
    return values


@pytest.mark.asyncio
async def test_get_by_reconstructed_flow_case_id_returns_source_link(
    db_session: AsyncSession,
) -> None:
    repo = SourceLinkRepository(db_session)
    source_link = await _create_source_link(db_session=db_session)

    result = await repo.get_by_reconstructed_flow_case_id(
        reconstructed_flow_case_id=source_link.reconstructed_flow_case_id
    )
    assert result is not None
    assert result.id == source_link.id
    assert result.project_id == source_link.project_id
    assert result.reconstructed_flow_case_id == source_link.reconstructed_flow_case_id
    assert result.source_version_key == source_link.source_version_key
    assert result.source_snapshot_id == source_link.source_snapshot_id
    assert result.status == source_link.status
    assert result.matched_source_file_id == source_link.matched_source_file_id
    assert result.matched_source_route_id == source_link.matched_source_route_id
    assert result.matched_source_symbol_id == source_link.matched_source_symbol_id
    assert result.start_line == source_link.start_line
    assert result.end_line == source_link.end_line
    assert result.runtime_clues == source_link.runtime_clues
    assert result.clues_used == source_link.clues_used
    assert result.candidates == source_link.candidates


@pytest.mark.asyncio
async def test_get_by_reconstructed_flow_case_id_returns_None(db_session: AsyncSession):
    reconstructed_case_id = uuid.UUID("00000000-0000-0000-0000-000000000000")
    repo = SourceLinkRepository(db_session)
    result = await repo.get_by_reconstructed_flow_case_id(
        reconstructed_flow_case_id=reconstructed_case_id
    )
    assert result is None


@pytest.mark.asyncio
async def test_get_by_reconstructed_flow_case_id_translates_sqlalchemy_error() -> None:
    original_error = SQLAlchemyError("database unavailable")
    mock_db = cast(
        AsyncSession,
        SimpleNamespace(
            execute=AsyncMock(side_effect=original_error),
        ),
    )
    repo = SourceLinkRepository(mock_db)

    with pytest.raises(SourceLinkRepositoryError) as exc_info:
        await repo.get_by_reconstructed_flow_case_id(
            reconstructed_flow_case_id=uuid.uuid4()
        )

    assert exc_info.value.__cause__ is original_error


@pytest.mark.asyncio
async def test_upsert_creates_source_link_when_existing_row_is_missing(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    source_version_key = uuid.uuid4()
    values = _source_link_values(
        project_id=project.id,
        source_version_key=source_version_key,
        status="waiting_snapshot",
        runtime_clues={"http_method": "GET", "http_route": "/test"},
        clues_used=["http_route", "http_method"],
        candidates=[{"source_file_id": None}],
    )
    repo = SourceLinkRepository(db_session)

    created = await repo.upsert_for_reconstructed_flow_case(
        reconstructed_flow_case_id=reconstructed_case.id,
        values=values,
    )
    fetched = await repo.get_by_reconstructed_flow_case_id(
        reconstructed_flow_case_id=reconstructed_case.id
    )

    assert created.id is not None
    assert created.project_id == project.id
    assert created.reconstructed_flow_case_id == reconstructed_case.id
    assert created.source_version_key == source_version_key
    assert created.source_snapshot_id is None
    assert created.status == "waiting_snapshot"
    assert created.runtime_clues == {
        "http_method": "GET",
        "http_route": "/test",
    }
    assert created.clues_used == ["http_route", "http_method"]
    assert created.candidates == [{"source_file_id": None}]
    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.reconstructed_flow_case_id == reconstructed_case.id
    assert fetched.source_version_key == source_version_key


@pytest.mark.asyncio
async def test_upsert_updates_existing_source_link_and_retains_row_id(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    existing = SourceLink(
        reconstructed_flow_case_id=reconstructed_case.id,
        **_source_link_values(project_id=project.id),
    )
    db_session.add(existing)
    await db_session.flush()
    existing_id = existing.id

    snapshot, source_file, source_route, source_symbol = await _create_source_graph(
        db_session,
        project_id=project.id,
    )
    source_version_key = uuid.uuid4()
    changed_values = {
        "source_version_key": source_version_key,
        "source_snapshot_id": snapshot.id,
        "status": "matched",
        "matched_source_file_id": source_file.id,
        "matched_source_route_id": source_route.id,
        "matched_source_symbol_id": source_symbol.id,
        "start_line": 21,
        "end_line": 34,
        "runtime_clues": {"http_method": "GET", "http_route": "/test"},
        "clues_used": ["http_route", "http_method"],
        "candidates": [{"source_file_id": str(source_file.id)}],
    }
    repo = SourceLinkRepository(db_session)

    updated = await repo.upsert_for_reconstructed_flow_case(
        reconstructed_flow_case_id=reconstructed_case.id,
        values=changed_values,
    )
    fetched = await repo.get_by_reconstructed_flow_case_id(
        reconstructed_flow_case_id=reconstructed_case.id
    )

    assert updated.id == existing_id
    assert updated.source_version_key == source_version_key
    assert updated.source_snapshot_id == snapshot.id
    assert updated.status == "matched"
    assert updated.matched_source_file_id == source_file.id
    assert updated.matched_source_route_id == source_route.id
    assert updated.matched_source_symbol_id == source_symbol.id
    assert updated.start_line == 21
    assert updated.end_line == 34
    assert updated.runtime_clues == {
        "http_method": "GET",
        "http_route": "/test",
    }
    assert updated.clues_used == ["http_route", "http_method"]
    assert updated.candidates == [{"source_file_id": str(source_file.id)}]
    assert fetched is not None
    assert fetched.id == existing_id
    assert fetched.status == "matched"
    assert fetched.matched_source_symbol_id == source_symbol.id


@pytest.mark.asyncio
async def test_upsert_preserves_explicit_none_values_by_clearing_existing_fields(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    snapshot, source_file, source_route, source_symbol = await _create_source_graph(
        db_session,
        project_id=project.id,
    )
    existing = SourceLink(
        reconstructed_flow_case_id=reconstructed_case.id,
        **_source_link_values(
            project_id=project.id,
            source_version_key=uuid.uuid4(),
            source_snapshot_id=snapshot.id,
            status="matched",
            matched_source_file_id=source_file.id,
            matched_source_route_id=source_route.id,
            matched_source_symbol_id=source_symbol.id,
            start_line=21,
            end_line=34,
            runtime_clues={"http_route": "/test"},
            clues_used=["http_route"],
        ),
    )
    db_session.add(existing)
    await db_session.flush()
    repo = SourceLinkRepository(db_session)

    updated = await repo.upsert_for_reconstructed_flow_case(
        reconstructed_flow_case_id=reconstructed_case.id,
        values={
            "source_snapshot_id": None,
            "matched_source_file_id": None,
            "matched_source_route_id": None,
            "matched_source_symbol_id": None,
            "start_line": None,
            "end_line": None,
        },
    )

    assert updated.id == existing.id
    assert updated.source_snapshot_id is None
    assert updated.matched_source_file_id is None
    assert updated.matched_source_route_id is None
    assert updated.matched_source_symbol_id is None
    assert updated.start_line is None
    assert updated.end_line is None
    assert updated.status == "matched"
    assert updated.runtime_clues == {"http_route": "/test"}
    assert updated.clues_used == ["http_route"]


@pytest.mark.asyncio
async def test_upsert_translates_integrity_error_to_constraint_error() -> None:
    original_error = IntegrityError(
        "INSERT INTO threadline_source_link",
        {},
        RuntimeError("constraint failed"),
    )
    execute_result = Mock()
    execute_result.scalar_one_or_none.return_value = None
    mock_db = cast(
        AsyncSession,
        SimpleNamespace(
            execute=AsyncMock(return_value=execute_result),
            add=Mock(),
            flush=AsyncMock(side_effect=original_error),
        ),
    )
    repo = SourceLinkRepository(mock_db)

    with pytest.raises(SourceLinkConstraintError) as exc_info:
        await repo.upsert_for_reconstructed_flow_case(
            reconstructed_flow_case_id=uuid.uuid4(),
            values=_source_link_values(project_id=uuid.uuid4()),
        )

    assert exc_info.value.__cause__ is original_error


@pytest.mark.asyncio
async def test_upsert_translates_sqlalchemy_error_to_repository_error() -> None:
    original_error = SQLAlchemyError("flush failed")
    execute_result = Mock()
    execute_result.scalar_one_or_none.return_value = None
    mock_db = cast(
        AsyncSession,
        SimpleNamespace(
            execute=AsyncMock(return_value=execute_result),
            add=Mock(),
            flush=AsyncMock(side_effect=original_error),
        ),
    )
    repo = SourceLinkRepository(mock_db)

    with pytest.raises(SourceLinkRepositoryError) as exc_info:
        await repo.upsert_for_reconstructed_flow_case(
            reconstructed_flow_case_id=uuid.uuid4(),
            values=_source_link_values(project_id=uuid.uuid4()),
        )

    assert not isinstance(exc_info.value, SourceLinkConstraintError)
    assert exc_info.value.__cause__ is original_error


def test_update_source_link_updates_only_supplied_values_and_returns_same_object() -> (
    None
):
    reconstructed_flow_case_id = uuid.uuid4()
    project_id = uuid.uuid4()
    source_version_key = uuid.uuid4()
    source_link = SourceLink(
        reconstructed_flow_case_id=reconstructed_flow_case_id,
        **_source_link_values(
            project_id=project_id,
            source_version_key=source_version_key,
            status="matched",
            start_line=20,
            end_line=35,
            runtime_clues={"http_route": "/test"},
            clues_used=["http_route"],
        ),
    )
    repo = SourceLinkRepository(cast(AsyncSession, SimpleNamespace()))

    result = repo._update_source_link(
        source_link=source_link,
        values={"status": "no_match", "start_line": None},
    )

    assert result is source_link
    assert result.status == "no_match"
    assert result.start_line is None
    assert result.end_line == 35
    assert result.project_id == project_id
    assert result.reconstructed_flow_case_id == reconstructed_flow_case_id
    assert result.source_version_key == source_version_key
    assert result.runtime_clues == {"http_route": "/test"}
    assert result.clues_used == ["http_route"]


@pytest.mark.asyncio
async def test_list_waiting_returns_matching_source_link(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    source_version_key = uuid.uuid4()
    source_link = await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=reconstructed_case.id,
        source_version_key=source_version_key,
        status="waiting_snapshot",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.list_waiting_by_project_and_source_version_key(
        project_id=project.id,
        source_version_key=source_version_key,
    )

    assert len(result) == 1
    assert result[0] is source_link


@pytest.mark.asyncio
async def test_list_waiting_filters_by_project_id(
    db_session: AsyncSession,
) -> None:
    first_project, first_case = await _create_project_and_reconstructed_case(db_session)
    second_project, second_case = await _create_project_and_reconstructed_case(
        db_session
    )
    source_version_key = uuid.uuid4()
    expected = await _insert_source_link(
        db_session,
        project_id=first_project.id,
        reconstructed_case_id=first_case.id,
        source_version_key=source_version_key,
        status="waiting_snapshot",
    )
    await _insert_source_link(
        db_session,
        project_id=second_project.id,
        reconstructed_case_id=second_case.id,
        source_version_key=source_version_key,
        status="waiting_snapshot",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.list_waiting_by_project_and_source_version_key(
        project_id=first_project.id,
        source_version_key=source_version_key,
    )

    assert [source_link.id for source_link in result] == [expected.id]


@pytest.mark.asyncio
async def test_list_waiting_filters_by_source_version_key(
    db_session: AsyncSession,
) -> None:
    project, first_case = await _create_project_and_reconstructed_case(db_session)
    second_case = await _create_reconstructed_case(
        db_session,
        project_id=project.id,
    )
    expected_key = uuid.uuid4()
    expected = await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=first_case.id,
        source_version_key=expected_key,
        status="waiting_snapshot",
    )
    await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=second_case.id,
        source_version_key=uuid.uuid4(),
        status="waiting_snapshot",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.list_waiting_by_project_and_source_version_key(
        project_id=project.id,
        source_version_key=expected_key,
    )

    assert [source_link.id for source_link in result] == [expected.id]


@pytest.mark.asyncio
async def test_list_waiting_filters_by_waiting_snapshot_status(
    db_session: AsyncSession,
) -> None:
    project, waiting_case = await _create_project_and_reconstructed_case(db_session)
    source_version_key = uuid.uuid4()
    waiting_link = await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=waiting_case.id,
        source_version_key=source_version_key,
        status="waiting_snapshot",
    )
    for status in ("matched", "no_match", "conflict"):
        reconstructed_case = await _create_reconstructed_case(
            db_session,
            project_id=project.id,
        )
        await _insert_source_link(
            db_session,
            project_id=project.id,
            reconstructed_case_id=reconstructed_case.id,
            source_version_key=source_version_key,
            status=status,
        )
    repo = SourceLinkRepository(db_session)

    result = await repo.list_waiting_by_project_and_source_version_key(
        project_id=project.id,
        source_version_key=source_version_key,
    )

    assert [source_link.id for source_link in result] == [waiting_link.id]


@pytest.mark.asyncio
async def test_list_waiting_returns_empty_when_nothing_matches(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=reconstructed_case.id,
        source_version_key=uuid.uuid4(),
        status="waiting_snapshot",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.list_waiting_by_project_and_source_version_key(
        project_id=project.id,
        source_version_key=uuid.uuid4(),
    )

    assert result == []


@pytest.mark.asyncio
async def test_list_waiting_eagerly_loads_reconstructed_flow_case(
    db_session: AsyncSession,
) -> None:
    expected_flow_id = f"waiting-flow-{uuid.uuid4()}"
    project, _ = await _create_project_and_reconstructed_case(db_session)
    project_id = project.id
    reconstructed_case = await _create_reconstructed_case(
        db_session,
        project_id=project_id,
        flow_id=expected_flow_id,
    )
    source_version_key = uuid.uuid4()
    await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=reconstructed_case.id,
        source_version_key=source_version_key,
        status="waiting_snapshot",
    )
    db_session.expire_all()
    repo = SourceLinkRepository(db_session)

    result = await repo.list_waiting_by_project_and_source_version_key(
        project_id=project_id,
        source_version_key=source_version_key,
    )

    assert len(result) == 1
    assert result[0].reconstructed_flow_case.flow_id == expected_flow_id


@pytest.mark.asyncio
async def test_list_waiting_translates_sqlalchemy_error() -> None:
    original_error = SQLAlchemyError("database unavailable")
    mock_db = cast(
        AsyncSession,
        SimpleNamespace(execute=AsyncMock(side_effect=original_error)),
    )
    repo = SourceLinkRepository(mock_db)

    with pytest.raises(SourceLinkRepositoryError) as exc_info:
        await repo.list_waiting_by_project_and_source_version_key(
            project_id=uuid.uuid4(),
            source_version_key=uuid.uuid4(),
        )

    assert exc_info.value.__cause__ is original_error


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_returns_matching_source_link(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    source_link = await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=reconstructed_case.id,
        source_version_key=uuid.uuid4(),
        status="waiting_snapshot",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.get_by_project_and_flow_id(
        project_id=project.id,
        flow_id=reconstructed_case.flow_id,
    )

    assert result is source_link


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_returns_none_for_wrong_project(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=reconstructed_case.id,
        source_version_key=None,
        status="missing_key",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.get_by_project_and_flow_id(
        project_id=uuid.uuid4(),
        flow_id=reconstructed_case.flow_id,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_returns_none_for_wrong_flow(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    await _insert_source_link(
        db_session,
        project_id=project.id,
        reconstructed_case_id=reconstructed_case.id,
        source_version_key=None,
        status="missing_key",
    )
    repo = SourceLinkRepository(db_session)

    result = await repo.get_by_project_and_flow_id(
        project_id=project.id,
        flow_id=f"missing-flow-{uuid.uuid4()}",
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_eagerly_loads_source_relationships(
    db_session: AsyncSession,
) -> None:
    project, reconstructed_case = await _create_project_and_reconstructed_case(
        db_session
    )
    project_id = project.id
    reconstructed_case_id = reconstructed_case.id
    flow_id = reconstructed_case.flow_id
    snapshot, source_file, source_route, source_symbol = await _create_source_graph(
        db_session,
        project_id=project_id,
    )
    expected_ids = (
        snapshot.id,
        source_file.id,
        source_route.id,
        source_symbol.id,
    )
    source_link = SourceLink(
        reconstructed_flow_case_id=reconstructed_case_id,
        **_source_link_values(
            project_id=project_id,
            source_version_key=uuid.uuid4(),
            source_snapshot_id=snapshot.id,
            status="matched",
            matched_source_file_id=source_file.id,
            matched_source_route_id=source_route.id,
            matched_source_symbol_id=source_symbol.id,
            start_line=21,
            end_line=34,
        ),
    )
    db_session.add(source_link)
    await db_session.flush()
    db_session.expire_all()
    repo = SourceLinkRepository(db_session)

    result = await repo.get_by_project_and_flow_id(
        project_id=project_id,
        flow_id=flow_id,
    )

    assert result is not None
    assert (
        result.source_snapshot.id,
        result.matched_source_file.id,
        result.matched_source_route.id,
        result.matched_source_symbol.id,
    ) == expected_ids


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_translates_sqlalchemy_error() -> None:
    original_error = SQLAlchemyError("database unavailable")
    mock_db = cast(
        AsyncSession,
        SimpleNamespace(execute=AsyncMock(side_effect=original_error)),
    )
    repo = SourceLinkRepository(mock_db)

    with pytest.raises(SourceLinkRepositoryError) as exc_info:
        await repo.get_by_project_and_flow_id(
            project_id=uuid.uuid4(),
            flow_id="flow-1",
        )

    assert exc_info.value.__cause__ is original_error


@pytest.mark.asyncio
async def test_get_by_project_and_flow_id_performs_no_mutation() -> None:
    expected = cast(SourceLink, SimpleNamespace())
    execute_result = Mock()
    execute_result.scalar_one_or_none.return_value = expected
    commit = AsyncMock()
    rollback = AsyncMock()
    flush = AsyncMock()
    add = Mock()
    mock_db = cast(
        AsyncSession,
        SimpleNamespace(
            execute=AsyncMock(return_value=execute_result),
            commit=commit,
            rollback=rollback,
            flush=flush,
            add=add,
        ),
    )
    repo = SourceLinkRepository(mock_db)

    result = await repo.get_by_project_and_flow_id(
        project_id=uuid.uuid4(),
        flow_id="flow-1",
    )

    assert result is expected
    commit.assert_not_awaited()
    rollback.assert_not_awaited()
    flush.assert_not_awaited()
    add.assert_not_called()
