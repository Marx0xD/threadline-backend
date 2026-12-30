from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
    SourceVersion,
)
from app.features.source_intelligence.repository import (
    SourceFileCreateData,
    SourceIntelligenceRepository,
    SourceIntelligenceRepositoryError,
    SourceRouteCreateData,
    SourceSnapshotBatchPersistenceData,
    SourceSnapshotConstraintError,
    SourceSymbolCreateData,
)
from app.features.threadline_project.models import ThreadlineProject

SNAPSHOT_HASH = "a" * 64
FILE_HASH = "b" * 64


async def _create_project(db_session: AsyncSession) -> ThreadlineProject:
    project = ThreadlineProject(
        project_name="Source Intelligence Test",
        project_id=f"source-intelligence-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    return project


async def _create_snapshot(
    db_session: AsyncSession,
    repo: SourceIntelligenceRepository,
    snapshot_hash: str = SNAPSHOT_HASH,
) -> tuple[ThreadlineProject, SourceSnapshot]:
    project = await _create_project(db_session)
    snapshot = await repo.create_source_snapshot(
        project_id=project.id,
        snapshot_hash=snapshot_hash,
        head_commit="c" * 40,
        is_dirty=False,
    )
    return project, snapshot


async def _create_source_file(
    db_session: AsyncSession,
    repo: SourceIntelligenceRepository,
) -> tuple[ThreadlineProject, SourceSnapshot, SourceFile]:
    project, snapshot = await _create_snapshot(db_session, repo)
    source_file = await repo.create_source_file(
        source_snapshot_id=snapshot.id,
        relative_path="app/main.py",
        file_hash=FILE_HASH,
        language="python",
        parse_status="parsed",
        error=None,
    )
    return project, snapshot, source_file


async def _create_source_symbol(
    db_session: AsyncSession,
    repo: SourceIntelligenceRepository,
) -> tuple[ThreadlineProject, SourceSnapshot, SourceFile, SourceSymbol]:
    project, snapshot, source_file = await _create_source_file(db_session, repo)
    source_symbol = await repo.create_source_symbol(
        source_file_id=source_file.id,
        symbol_type="function",
        name="main",
        qualified_name="app.main.main",
        start_line=3,
        end_line=8,
    )
    return project, snapshot, source_file, source_symbol


@pytest.mark.asyncio
async def test_get_symbol_by_project_and_id_returns_symbol_with_provenance(
    db_session,
):
    repo = SourceIntelligenceRepository(db_session)
    project, snapshot, source_file, source_symbol = await _create_source_symbol(
        db_session,
        repo,
    )

    result = await repo.get_symbol_by_project_and_id(
        project_id=project.id,
        symbol_id=source_symbol.id,
    )

    assert result is not None
    assert result.id == source_symbol.id
    assert result.source_file.id == source_file.id
    assert result.source_file.source_snapshot.id == snapshot.id
    assert result.source_file.source_snapshot.project_id == project.id


@pytest.mark.asyncio
async def test_get_symbol_by_project_and_id_returns_none_for_unknown_symbol(
    db_session,
):
    repo = SourceIntelligenceRepository(db_session)
    project = await _create_project(db_session)

    result = await repo.get_symbol_by_project_and_id(
        project_id=project.id,
        symbol_id=uuid4(),
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_symbol_by_project_and_id_returns_none_for_another_project(
    db_session,
):
    repo = SourceIntelligenceRepository(db_session)
    _, _, _, source_symbol = await _create_source_symbol(db_session, repo)
    other_project = await _create_project(db_session)

    result = await repo.get_symbol_by_project_and_id(
        project_id=other_project.id,
        symbol_id=source_symbol.id,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_symbol_by_project_and_id_translates_sqlalchemy_failure():
    db = AsyncMock(spec=AsyncSession)
    db.execute.side_effect = SQLAlchemyError("database unavailable")
    repo = SourceIntelligenceRepository(db)

    with pytest.raises(SourceIntelligenceRepositoryError) as exc_info:
        await repo.get_symbol_by_project_and_id(
            project_id=uuid4(),
            symbol_id=uuid4(),
        )

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)


@pytest.mark.asyncio
async def test_get_snapshot_by_project_and_hash_returns_snapshot(db_session):
    repo = SourceIntelligenceRepository(db_session)
    project, expected_snapshot = await _create_snapshot(db_session, repo)

    snapshot = await repo.get_snapshot_by_project_and_hash(
        project_id=project.id,
        snapshot_hash=SNAPSHOT_HASH,
    )

    assert snapshot is not None
    assert snapshot.id == expected_snapshot.id


@pytest.mark.asyncio
async def test_get_snapshot_by_project_and_hash_returns_none_when_missing(db_session):
    repo = SourceIntelligenceRepository(db_session)
    project = await _create_project(db_session)

    snapshot = await repo.get_snapshot_by_project_and_hash(
        project_id=project.id,
        snapshot_hash=SNAPSHOT_HASH,
    )

    assert snapshot is None


@pytest.mark.asyncio
async def test_create_source_snapshot_persists_snapshot(db_session):
    repo = SourceIntelligenceRepository(db_session)
    project = await _create_project(db_session)

    snapshot = await repo.create_source_snapshot(
        project_id=project.id,
        snapshot_hash=SNAPSHOT_HASH,
        head_commit="c" * 40,
        is_dirty=True,
    )
    result = await db_session.execute(
        select(SourceSnapshot).where(SourceSnapshot.id == snapshot.id)
    )
    saved_snapshot = result.scalar_one()

    assert saved_snapshot.project_id == project.id
    assert saved_snapshot.snapshot_hash == SNAPSHOT_HASH
    assert saved_snapshot.head_commit == "c" * 40
    assert saved_snapshot.is_dirty is True
    assert saved_snapshot.created_at is not None


@pytest.mark.asyncio
async def test_create_source_snapshot_maps_duplicate_to_constraint_error(db_session):
    repo = SourceIntelligenceRepository(db_session)
    project = await _create_project(db_session)
    await repo.create_source_snapshot(
        project_id=project.id,
        snapshot_hash=SNAPSHOT_HASH,
        head_commit=None,
        is_dirty=False,
    )

    with pytest.raises(SourceSnapshotConstraintError):
        await repo.create_source_snapshot(
            project_id=project.id,
            snapshot_hash=SNAPSHOT_HASH,
            head_commit=None,
            is_dirty=False,
        )


@pytest.mark.asyncio
async def test_create_source_file_persists_file(db_session):
    repo = SourceIntelligenceRepository(db_session)
    _, snapshot = await _create_snapshot(db_session, repo)

    source_file = await repo.create_source_file(
        source_snapshot_id=snapshot.id,
        relative_path="app/main.py",
        file_hash=FILE_HASH,
        language="python",
        parse_status="failed",
        error="Syntax error",
    )
    result = await db_session.execute(
        select(SourceFile).where(SourceFile.id == source_file.id)
    )
    saved_file = result.scalar_one()

    assert saved_file.source_snapshot_id == snapshot.id
    assert saved_file.relative_path == "app/main.py"
    assert saved_file.file_hash == FILE_HASH
    assert saved_file.language == "python"
    assert saved_file.parse_status == "failed"
    assert saved_file.error == "Syntax error"


@pytest.mark.asyncio
async def test_create_source_symbol_persists_symbol(db_session):
    repo = SourceIntelligenceRepository(db_session)
    _, _, source_file = await _create_source_file(db_session, repo)

    source_symbol = await repo.create_source_symbol(
        source_file_id=source_file.id,
        symbol_type="function",
        name="main",
        qualified_name="app.main.main",
        start_line=3,
        end_line=8,
    )
    result = await db_session.execute(
        select(SourceSymbol).where(SourceSymbol.id == source_symbol.id)
    )
    saved_symbol = result.scalar_one()

    assert saved_symbol.source_file_id == source_file.id
    assert saved_symbol.symbol_type == "function"
    assert saved_symbol.name == "main"
    assert saved_symbol.qualified_name == "app.main.main"
    assert saved_symbol.start_line == 3
    assert saved_symbol.end_line == 8


@pytest.mark.asyncio
async def test_create_source_route_persists_route(db_session):
    repo = SourceIntelligenceRepository(db_session)
    _, _, source_file = await _create_source_file(db_session, repo)

    source_route = await repo.create_source_route(
        source_file_id=source_file.id,
        method="GET",
        path="/health",
        handler="health",
        start_line=10,
        end_line=14,
    )
    result = await db_session.execute(
        select(SourceRoute).where(SourceRoute.id == source_route.id)
    )
    saved_route = result.scalar_one()

    assert saved_route.source_file_id == source_file.id
    assert saved_route.method == "GET"
    assert saved_route.path == "/health"
    assert saved_route.handler == "health"
    assert saved_route.start_line == 10
    assert saved_route.end_line == 14


@pytest.mark.asyncio
async def test_create_files_with_children_persists_nested_metadata(db_session):
    repo = SourceIntelligenceRepository(db_session)
    project, snapshot = await _create_snapshot(db_session, repo)
    files = [
        SourceFileCreateData(
            relative_path="app/main.py",
            file_hash=FILE_HASH,
            language="python",
            parse_status="parsed",
            error=None,
            symbols=[
                SourceSymbolCreateData(
                    symbol_type="function",
                    name="main",
                    qualified_name="app.main.main",
                    start_line=3,
                    end_line=8,
                )
            ],
            routes=[
                SourceRouteCreateData(
                    method="GET",
                    path="/health",
                    handler="health",
                    start_line=10,
                    end_line=14,
                )
            ],
        ),
        SourceFileCreateData(
            relative_path="app/empty.py",
            file_hash="d" * 64,
            language="python",
            parse_status="parsed",
            error=None,
            symbols=[],
            routes=[],
        ),
    ]

    created_files = await repo.create_files_with_children_for_snapshot(
        source_snapshot_id=snapshot.id,
        files=files,
    )
    loaded_snapshot = await repo.get_snapshot_by_project_and_hash(
        project_id=project.id,
        snapshot_hash=SNAPSHOT_HASH,
    )

    assert len(created_files) == 2
    assert loaded_snapshot is not None
    assert len(loaded_snapshot.source_files) == 2

    loaded_files = {
        source_file.relative_path: source_file
        for source_file in loaded_snapshot.source_files
    }
    main_file = loaded_files["app/main.py"]
    empty_file = loaded_files["app/empty.py"]

    assert len(main_file.source_symbols) == 1
    assert main_file.source_symbols[0].name == "main"
    assert len(main_file.source_routes) == 1
    assert main_file.source_routes[0].path == "/health"
    assert empty_file.source_symbols == []
    assert empty_file.source_routes == []


@pytest.mark.asyncio
async def test_create_files_with_children_accepts_empty_file_list(db_session):
    repo = SourceIntelligenceRepository(db_session)
    _, snapshot = await _create_snapshot(db_session, repo)

    created_files = await repo.create_files_with_children_for_snapshot(
        source_snapshot_id=snapshot.id,
        files=[],
    )

    assert created_files == []


@pytest.mark.asyncio
async def test_batch_persistence_uses_complete_row_collections(db_session):
    repo = SourceIntelligenceRepository(db_session)
    project = await _create_project(db_session)
    snapshot_id, source_file_id, version_id = uuid4(), uuid4(), uuid4()
    symbol_id, route_id = uuid4(), uuid4()
    source_version_key = uuid4()

    await repo.persist_snapshot_batch(
        SourceSnapshotBatchPersistenceData(
            snapshot_rows=[
                {
                    "id": snapshot_id,
                    "project_id": project.id,
                    "snapshot_hash": "f" * 64,
                    "head_commit": None,
                    "is_dirty": False,
                }
            ],
            file_rows=[
                {
                    "id": source_file_id,
                    "source_snapshot_id": snapshot_id,
                    "relative_path": "app/main.py",
                    "file_hash": FILE_HASH,
                    "language": "python",
                    "parse_status": "success",
                    "error": None,
                }
            ],
            symbol_rows=[
                {
                    "id": symbol_id,
                    "source_file_id": source_file_id,
                    "symbol_type": "function",
                    "name": "main",
                    "qualified_name": "app.main.main",
                    "start_line": 1,
                    "end_line": 2,
                }
            ],
            route_rows=[
                {
                    "id": route_id,
                    "source_file_id": source_file_id,
                    "method": "GET",
                    "path": "/health",
                    "handler": "health",
                    "start_line": 1,
                    "end_line": 2,
                }
            ],
            source_version_rows=[
                {
                    "id": version_id,
                    "project_id": project.id,
                    "source_snapshot_id": snapshot_id,
                    "source_version_key": source_version_key,
                }
            ],
        )
    )

    mappings = await repo.get_source_versions_by_project_and_keys(
        project_id=project.id,
        source_version_keys=[source_version_key],
    )
    result = await db_session.execute(
        select(SourceVersion).where(SourceVersion.id == version_id)
    )

    assert result.scalar_one().source_snapshot_id == snapshot_id
    assert mappings[0].snapshot_hash == "f" * 64


@pytest.mark.asyncio
async def test_batch_persistence_executes_once_per_nonempty_table_for_many_rows():
    db = AsyncMock(spec=AsyncSession)
    repo = SourceIntelligenceRepository(db)
    project_id = uuid4()
    snapshot_id = uuid4()
    source_version_key = uuid4()
    file_rows = [
        {
            "id": uuid4(),
            "source_snapshot_id": snapshot_id,
            "relative_path": f"app/file_{index}.py",
            "file_hash": f"{index:064x}"[-64:],
            "language": "python",
            "parse_status": "success",
            "error": None,
        }
        for index in range(200)
    ]

    await repo.persist_snapshot_batch(
        SourceSnapshotBatchPersistenceData(
            snapshot_rows=[
                {
                    "id": snapshot_id,
                    "project_id": project_id,
                    "snapshot_hash": "f" * 64,
                    "head_commit": None,
                    "is_dirty": False,
                }
            ],
            file_rows=file_rows,
            symbol_rows=[
                {
                    "id": uuid4(),
                    "source_file_id": row["id"],
                    "symbol_type": "function",
                    "name": f"handler_{index}",
                    "qualified_name": None,
                    "start_line": 1,
                    "end_line": 2,
                }
                for index, row in enumerate(file_rows)
            ],
            route_rows=[
                {
                    "id": uuid4(),
                    "source_file_id": row["id"],
                    "method": "GET",
                    "path": f"/items/{index}",
                    "handler": f"handler_{index}",
                    "start_line": 1,
                    "end_line": 2,
                }
                for index, row in enumerate(file_rows)
            ],
            source_version_rows=[
                {
                    "id": uuid4(),
                    "project_id": project_id,
                    "source_snapshot_id": snapshot_id,
                    "source_version_key": source_version_key,
                }
            ],
        )
    )

    assert db.execute.await_count == 5
    assert [call.args[0].table.name for call in db.execute.await_args_list] == [
        "threadline_source_snapshot",
        "threadline_source_file",
        "threadline_source_symbol",
        "threadline_source_route",
        "threadline_source_version",
    ]
    assert len(db.execute.await_args_list[1].args[1]) == 200
