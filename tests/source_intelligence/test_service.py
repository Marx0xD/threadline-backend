from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.features.source_intelligence.repository import (
    SourceIntelligenceRepositoryError,
    SourceSnapshotConstraintError,
)
from app.features.source_intelligence.schemas import SourceSnapshotUploadRequest
from app.features.source_intelligence.service import (
    InvalidSourceSnapshotIngestionKeyError,
    SourceSnapshotService,
    SourceSnapshotServiceError,
)


SNAPSHOT_HASH = "a" * 64
FILE_HASH = "b" * 64
HEAD_COMMIT = "c" * 40


class FakeDb:
    def __init__(self) -> None:
        self.commit_count = 0
        self.rollback_count = 0

    async def commit(self) -> None:
        self.commit_count += 1

    async def rollback(self) -> None:
        self.rollback_count += 1


class FakeSourceIntelligenceRepository:
    def __init__(self) -> None:
        self.get_snapshot_results = []
        self.created_snapshot = SimpleNamespace(id=uuid4())
        self.create_snapshot_error = None
        self.created_files = None
        self.create_files_error = None
        self.get_calls = []
        self.create_snapshot_calls = []
        self.create_files_calls = []

    async def get_snapshot_by_project_and_hash(self, project_id, snapshot_hash):
        self.get_calls.append(
            {
                "project_id": project_id,
                "snapshot_hash": snapshot_hash,
            }
        )
        if self.get_snapshot_results:
            return self.get_snapshot_results.pop(0)
        return None

    async def create_source_snapshot(
        self,
        project_id,
        snapshot_hash,
        head_commit,
        is_dirty,
    ):
        self.create_snapshot_calls.append(
            {
                "project_id": project_id,
                "snapshot_hash": snapshot_hash,
                "head_commit": head_commit,
                "is_dirty": is_dirty,
            }
        )
        if self.create_snapshot_error is not None:
            raise self.create_snapshot_error
        return self.created_snapshot

    async def create_files_with_children_for_snapshot(
        self,
        source_snapshot_id,
        files,
    ):
        self.create_files_calls.append(
            {
                "source_snapshot_id": source_snapshot_id,
                "files": files,
            }
        )
        if self.create_files_error is not None:
            raise self.create_files_error
        self.created_files = files
        return []


def build_payload() -> SourceSnapshotUploadRequest:
    return SourceSnapshotUploadRequest(
        snapshot_hash=SNAPSHOT_HASH,
        head_commit=HEAD_COMMIT,
        is_dirty=False,
        files=[
            {
                "relative_path": "app/main.py",
                "file_hash": FILE_HASH,
                "language": "python",
                "parse_status": "parsed",
                "error": None,
                "symbols": [
                    {
                        "symbol_type": "function",
                        "name": "main",
                        "qualified_name": "app.main.main",
                        "start_line": 3,
                        "end_line": 8,
                    },
                    {
                        "symbol_type": "class",
                        "name": "App",
                        "qualified_name": "app.main.App",
                        "start_line": 10,
                        "end_line": 20,
                    },
                ],
                "routes": [
                    {
                        "http_method": "get",
                        "route_path": "/health",
                        "handler_name": "health",
                        "start_line": 30,
                        "end_line": 34,
                    }
                ],
            },
            {
                "relative_path": "app/empty.py",
                "file_hash": "d" * 64,
                "language": "python",
                "parse_status": "parsed",
                "symbols": [],
                "routes": [],
            },
        ],
    )


def build_service(project_id):
    db = FakeDb()
    repo = FakeSourceIntelligenceRepository()
    service = SourceSnapshotService(db)
    service.repository = repo
    service._resolve_project_id_for_ingestion_key = AsyncMock(
        return_value=project_id
    )
    return service, db, repo


@pytest.mark.asyncio
async def test_new_snapshot_returns_accepted_commits_and_maps_symbols() -> None:
    project_id = uuid4()
    service, db, repo = build_service(project_id)
    payload = build_payload()

    response = await service.ingest_snapshot_metadata(
        raw_ingestion_key="raw-key",
        payload=payload,
    )

    assert response.status == "accepted"
    assert response.project_id == project_id
    assert response.snapshot_id == repo.created_snapshot.id
    assert response.snapshot_hash == SNAPSHOT_HASH
    assert response.file_count == 2
    assert response.symbol_count == 2
    assert response.route_count == 1
    assert db.commit_count == 1
    assert db.rollback_count == 0

    service._resolve_project_id_for_ingestion_key.assert_awaited_once_with(
        "raw-key"
    )
    assert repo.create_snapshot_calls == [
        {
            "project_id": project_id,
            "snapshot_hash": SNAPSHOT_HASH,
            "head_commit": HEAD_COMMIT,
            "is_dirty": False,
        }
    ]
    assert len(repo.create_files_calls) == 1
    created_file = repo.created_files[0]
    assert created_file.symbols[0].symbol_type == "function"
    assert created_file.symbols[1].symbol_type == "class"
    assert created_file.routes[0].method == "GET"


@pytest.mark.asyncio
async def test_existing_snapshot_returns_existing_without_creating_metadata() -> None:
    project_id = uuid4()
    existing_snapshot = SimpleNamespace(id=uuid4())
    service, db, repo = build_service(project_id)
    repo.get_snapshot_results = [existing_snapshot]

    response = await service.ingest_snapshot_metadata(
        raw_ingestion_key="raw-key",
        payload=build_payload(),
    )

    assert response.status == "existing"
    assert response.snapshot_id == existing_snapshot.id
    assert response.project_id == project_id
    assert response.file_count == 2
    assert response.symbol_count == 2
    assert response.route_count == 1
    assert repo.create_snapshot_calls == []
    assert repo.create_files_calls == []
    assert db.commit_count == 0
    assert db.rollback_count == 0


@pytest.mark.asyncio
async def test_repository_failure_rolls_back_and_raises_service_error() -> None:
    project_id = uuid4()
    service, db, repo = build_service(project_id)
    repo.create_files_error = SourceIntelligenceRepositoryError(
        "repository failed"
    )

    with pytest.raises(SourceSnapshotServiceError):
        await service.ingest_snapshot_metadata(
            raw_ingestion_key="raw-key",
            payload=build_payload(),
        )

    assert db.rollback_count == 1
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_invalid_key_exception_remains_distinguishable() -> None:
    db = FakeDb()
    service = SourceSnapshotService(db)
    service._resolve_project_id_for_ingestion_key = AsyncMock(
        side_effect=InvalidSourceSnapshotIngestionKeyError("invalid")
    )

    with pytest.raises(InvalidSourceSnapshotIngestionKeyError):
        await service.ingest_snapshot_metadata(
            raw_ingestion_key="bad-key",
            payload=build_payload(),
        )

    assert db.rollback_count == 0
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_constraint_failure_rolls_back_reloads_and_returns_existing() -> None:
    project_id = uuid4()
    existing_snapshot = SimpleNamespace(id=uuid4())
    service, db, repo = build_service(project_id)
    repo.get_snapshot_results = [None, existing_snapshot]
    repo.create_snapshot_error = SourceSnapshotConstraintError("constraint")

    response = await service.ingest_snapshot_metadata(
        raw_ingestion_key="raw-key",
        payload=build_payload(),
    )

    assert response.status == "existing"
    assert response.snapshot_id == existing_snapshot.id
    assert db.rollback_count == 1
    assert db.commit_count == 0
    assert len(repo.get_calls) == 2


@pytest.mark.asyncio
async def test_constraint_failure_without_matching_snapshot_raises_service_error() -> None:
    project_id = uuid4()
    service, db, repo = build_service(project_id)
    repo.get_snapshot_results = [None, None]
    repo.create_snapshot_error = SourceSnapshotConstraintError("constraint")

    with pytest.raises(SourceSnapshotServiceError):
        await service.ingest_snapshot_metadata(
            raw_ingestion_key="raw-key",
            payload=build_payload(),
        )

    assert db.rollback_count == 1
    assert db.commit_count == 0
