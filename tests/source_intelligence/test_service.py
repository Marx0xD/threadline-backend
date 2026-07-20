from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.features.source_intelligence.repository import (
    SourceIntelligenceRepositoryError,
    SourceSnapshotConstraintError,
    SourceVersionMapping,
)
from app.features.source_intelligence.schemas import SourceSnapshotBatchUploadRequest
from app.features.source_intelligence.service import (
    InvalidSourceSnapshotIngestionKeyError,
    SourceSnapshotService,
    SourceSnapshotServiceError,
    SourceVersionConflictError,
)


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
        self.version_mappings: list[SourceVersionMapping] = []
        self.recovered_version_mappings: list[SourceVersionMapping] = []
        self.snapshots: list[SimpleNamespace] = []
        self.persist_error: Exception | None = None
        self.version_queries: list[dict] = []
        self.snapshot_queries: list[dict] = []
        self.persist_calls = []

    async def get_source_versions_by_project_and_keys(self, **kwargs):
        self.version_queries.append(kwargs)
        if self.persist_calls and self.recovered_version_mappings:
            return self.recovered_version_mappings
        return self.version_mappings

    async def get_snapshots_by_project_and_hashes(self, **kwargs):
        self.snapshot_queries.append(kwargs)
        return self.snapshots

    async def persist_snapshot_batch(self, data):
        self.persist_calls.append(data)
        if self.persist_error is not None:
            raise self.persist_error


def snapshot_item(key: UUID, snapshot_hash: str, *, files=None) -> dict:
    return {
        "source_version_key": str(key),
        "snapshot_hash": snapshot_hash,
        "head_commit": HEAD_COMMIT,
        "is_dirty": False,
        "files": files or [],
    }


def file_payload(index: int) -> dict:
    return {
        "relative_path": f"app/file_{index}.py",
        "file_hash": f"{index:064x}"[-64:],
        "language": "python",
        "parse_status": "success",
        "symbols": [
            {
                "kind": "function",
                "name": f"handler_{index}",
                "qualified_name": f"app.file_{index}.handler_{index}",
                "start_line": 1,
                "end_line": 2,
            }
        ],
        "routes": [
            {
                "method": "GET",
                "path": f"/items/{index}",
                "handler": f"handler_{index}",
                "start_line": 1,
                "end_line": 2,
            }
        ],
    }


def payload(*items: dict) -> SourceSnapshotBatchUploadRequest:
    return SourceSnapshotBatchUploadRequest(snapshots=list(items))


def build_service(project_id: UUID):
    db = FakeDb()
    service = SourceSnapshotService(db)
    repo = FakeSourceIntelligenceRepository()
    service.repository = repo
    service._resolve_project_id_for_ingestion_key = AsyncMock(return_value=project_id)
    return service, db, repo


@pytest.mark.asyncio
async def test_batch_accepts_several_new_snapshots_with_one_key_lookup_and_commit():
    project_id = uuid4()
    first_key, second_key = uuid4(), uuid4()
    service, db, repo = build_service(project_id)

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(
            snapshot_item(first_key, "a" * 64, files=[file_payload(1)]),
            snapshot_item(second_key, "b" * 64, files=[file_payload(2)]),
        ),
    )

    assert [item.status for item in result.results] == ["accepted", "accepted"]
    service._resolve_project_id_for_ingestion_key.assert_awaited_once_with("raw-key")
    assert len(repo.version_queries) == len(repo.snapshot_queries) == 1
    assert len(repo.persist_calls) == 1
    assert len(repo.persist_calls[0].snapshot_rows) == 2
    assert len(repo.persist_calls[0].source_version_rows) == 2
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_batch_builds_one_file_insert_collection_for_two_hundred_files():
    project_id, key = uuid4(), uuid4()
    service, _, repo = build_service(project_id)
    files = [file_payload(index) for index in range(200)]

    await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(snapshot_item(key, "a" * 64, files=files)),
    )

    assert len(repo.persist_calls) == 1
    data = repo.persist_calls[0]
    assert len(data.file_rows) == len(data.symbol_rows) == len(data.route_rows) == 200


@pytest.mark.asyncio
async def test_batch_reuses_existing_snapshot_and_inserts_only_source_versions():
    project_id, first_key, second_key = uuid4(), uuid4(), uuid4()
    existing_snapshot = SimpleNamespace(id=uuid4(), snapshot_hash="a" * 64)
    service, db, repo = build_service(project_id)
    repo.snapshots = [existing_snapshot]

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(
            snapshot_item(first_key, "a" * 64),
            snapshot_item(second_key, "a" * 64),
        ),
    )

    assert [item.status for item in result.results] == ["accepted", "accepted"]
    data = repo.persist_calls[0]
    assert data.snapshot_rows == data.file_rows == data.symbol_rows == data.route_rows == []
    assert len(data.source_version_rows) == 2
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_batch_returns_existing_and_new_results_in_request_order():
    project_id, existing_key, new_key = uuid4(), uuid4(), uuid4()
    service, _, repo = build_service(project_id)
    repo.version_mappings = [
        SourceVersionMapping(existing_key, uuid4(), "a" * 64),
    ]

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(snapshot_item(existing_key, "a" * 64), snapshot_item(new_key, "b" * 64)),
    )

    assert [item.status for item in result.results] == ["existing", "accepted"]
    assert len(repo.persist_calls[0].snapshot_rows) == 1


@pytest.mark.asyncio
async def test_duplicate_identical_items_are_deterministic_without_duplicate_rows():
    project_id, key = uuid4(), uuid4()
    service, _, repo = build_service(project_id)
    item = snapshot_item(key, "a" * 64)

    result = await service.ingest_snapshot_metadata_batch("raw-key", payload(item, item))

    assert [item.status for item in result.results] == ["accepted", "accepted"]
    assert len(repo.persist_calls[0].snapshot_rows) == 1
    assert len(repo.persist_calls[0].source_version_rows) == 1


@pytest.mark.asyncio
async def test_conflicting_key_hashes_reject_before_persistence():
    project_id, key = uuid4(), uuid4()
    service, db, repo = build_service(project_id)

    with pytest.raises(SourceVersionConflictError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key",
            payload(snapshot_item(key, "a" * 64), snapshot_item(key, "b" * 64)),
        )

    assert repo.persist_calls == []
    assert db.commit_count == db.rollback_count == 0


@pytest.mark.asyncio
async def test_existing_key_with_different_hash_is_a_conflict():
    project_id, key = uuid4(), uuid4()
    service, _, repo = build_service(project_id)
    repo.version_mappings = [SourceVersionMapping(key, uuid4(), "a" * 64)]

    with pytest.raises(SourceVersionConflictError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key", payload(snapshot_item(key, "b" * 64))
        )

    assert repo.persist_calls == []


@pytest.mark.asyncio
async def test_repository_failure_rolls_back_once_and_raises_service_error():
    service, db, repo = build_service(uuid4())
    repo.persist_error = SourceIntelligenceRepositoryError("failed")

    with pytest.raises(SourceSnapshotServiceError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key", payload(snapshot_item(uuid4(), "a" * 64))
        )

    assert db.rollback_count == 1
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_invalid_key_exception_remains_distinguishable():
    db = FakeDb()
    service = SourceSnapshotService(db)
    service._resolve_project_id_for_ingestion_key = AsyncMock(
        side_effect=InvalidSourceSnapshotIngestionKeyError("invalid")
    )

    with pytest.raises(InvalidSourceSnapshotIngestionKeyError):
        await service.ingest_snapshot_metadata_batch(
            "bad-key", payload(snapshot_item(uuid4(), "a" * 64))
        )

    assert db.rollback_count == db.commit_count == 0


@pytest.mark.asyncio
async def test_constraint_race_rolls_back_once_and_reloads_set_based_mappings():
    project_id, key = uuid4(), uuid4()
    service, db, repo = build_service(project_id)
    repo.persist_error = SourceSnapshotConstraintError("race")
    repo.recovered_version_mappings = [SourceVersionMapping(key, uuid4(), "a" * 64)]

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key", payload(snapshot_item(key, "a" * 64))
    )

    assert result.results[0].status == "existing"
    assert db.rollback_count == 1
    assert len(repo.version_queries) == 2
    assert len(repo.snapshot_queries) == 2


@pytest.mark.asyncio
async def test_constraint_race_with_different_mapping_is_a_conflict():
    project_id, key = uuid4(), uuid4()
    service, db, repo = build_service(project_id)
    repo.persist_error = SourceSnapshotConstraintError("race")
    repo.recovered_version_mappings = [
        SourceVersionMapping(key, uuid4(), "b" * 64)
    ]

    with pytest.raises(SourceVersionConflictError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key", payload(snapshot_item(key, "a" * 64))
        )

    assert db.rollback_count == 1
    assert len(repo.version_queries) == 2
    assert len(repo.snapshot_queries) == 2
