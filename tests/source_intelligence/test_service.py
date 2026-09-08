from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.features.source_intelligence.service as service_module
from app.features.source_intelligence.repository import (
    SourceIntelligenceRepository,
    SourceIntelligenceRepositoryError,
    SourceSnapshotBatchPersistenceData,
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
from app.features.threadline_project.models import ThreadlineProject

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
        self.persist_errors: list[Exception | None] = []
        self.version_query_results: list[list[SourceVersionMapping]] = []
        self.snapshot_query_results: list[list[SimpleNamespace]] = []
        self.version_queries: list[dict] = []
        self.snapshot_queries: list[dict] = []
        self.persist_calls = []

    async def get_source_versions_by_project_and_keys(self, **kwargs):
        self.version_queries.append(kwargs)
        if self.version_query_results:
            return self.version_query_results.pop(0)
        if self.persist_calls and self.recovered_version_mappings:
            return self.recovered_version_mappings
        return self.version_mappings

    async def get_snapshots_by_project_and_hashes(self, **kwargs):
        self.snapshot_queries.append(kwargs)
        if self.snapshot_query_results:
            return self.snapshot_query_results.pop(0)
        return self.snapshots

    async def persist_snapshot_batch(self, data):
        self.persist_calls.append(data)
        if self.persist_errors:
            error = self.persist_errors.pop(0)
            if error is not None:
                raise error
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

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "accepted",
        "accepted",
    ]
    service._resolve_project_id_for_ingestion_key.assert_awaited_once_with("raw-key")
    assert len(repo.version_queries) == len(repo.snapshot_queries) == 1
    assert len(repo.persist_calls) == 1
    assert len(repo.persist_calls[0].snapshot_rows) == 2
    assert len(repo.persist_calls[0].source_version_rows) == 2
    assert result.created_source_symbol_ids == tuple(
        row["id"] for row in repo.persist_calls[0].symbol_rows
    )
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_raw_ingestion_key_is_not_logged_returned_or_persisted(caplog):
    raw_ingestion_key = "tl_secret-that-must-not-escape"
    service, _, repo = build_service(uuid4())

    result = await service.ingest_snapshot_metadata_batch(
        raw_ingestion_key,
        payload(snapshot_item(uuid4(), "a" * 64)),
    )

    assert raw_ingestion_key not in caplog.text
    assert raw_ingestion_key not in result.response.model_dump_json()
    assert raw_ingestion_key not in repr(repo.persist_calls[0])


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

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "accepted",
        "accepted",
    ]
    data = repo.persist_calls[0]
    assert (
        data.snapshot_rows
        == data.file_rows
        == data.symbol_rows
        == data.route_rows
        == []
    )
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
        payload(
            snapshot_item(existing_key, "a" * 64), snapshot_item(new_key, "b" * 64)
        ),
    )

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "existing",
        "accepted",
    ]
    assert len(repo.persist_calls[0].snapshot_rows) == 1


@pytest.mark.asyncio
async def test_duplicate_identical_items_are_deterministic_without_duplicate_rows():
    project_id, key = uuid4(), uuid4()
    service, _, repo = build_service(project_id)
    item = snapshot_item(key, "a" * 64)

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key", payload(item, item)
    )

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "accepted",
        "accepted",
    ]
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

    assert result.project_id == project_id
    assert result.response.results[0].status == "existing"
    assert db.rollback_count == 1
    assert len(repo.version_queries) == 2
    assert len(repo.snapshot_queries) == 2


@pytest.mark.asyncio
async def test_constraint_race_with_different_mapping_is_a_conflict():
    project_id, key = uuid4(), uuid4()
    service, db, repo = build_service(project_id)
    repo.persist_error = SourceSnapshotConstraintError("race")
    repo.recovered_version_mappings = [SourceVersionMapping(key, uuid4(), "b" * 64)]

    with pytest.raises(SourceVersionConflictError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key", payload(snapshot_item(key, "a" * 64))
        )

    assert db.rollback_count == 1
    assert len(repo.version_queries) == 2
    assert len(repo.snapshot_queries) == 2


@pytest.mark.asyncio
async def test_different_keys_same_snapshot_race_creates_only_missing_versions():
    project_id, first_key, second_key = uuid4(), uuid4(), uuid4()
    snapshot_id = uuid4()
    existing_snapshot = SimpleNamespace(id=snapshot_id, snapshot_hash="a" * 64)
    service, db, repo = build_service(project_id)
    repo.version_query_results = [[], []]
    repo.snapshot_query_results = [[], [existing_snapshot]]
    repo.persist_errors = [SourceSnapshotConstraintError("race"), None]

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(
            snapshot_item(first_key, "a" * 64),
            snapshot_item(second_key, "a" * 64),
        ),
    )

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "accepted",
        "accepted",
    ]
    recovery_data = repo.persist_calls[1]
    assert recovery_data.snapshot_rows == []
    assert recovery_data.file_rows == []
    assert recovery_data.symbol_rows == []
    assert recovery_data.route_rows == []
    assert {
        row["source_version_key"]: row["source_snapshot_id"]
        for row in recovery_data.source_version_rows
    } == {first_key: snapshot_id, second_key: snapshot_id}
    assert db.rollback_count == 1
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_mixed_race_returns_existing_and_creates_missing_version():
    project_id, existing_key, missing_key = uuid4(), uuid4(), uuid4()
    snapshot_id = uuid4()
    service, db, repo = build_service(project_id)
    repo.version_query_results = [
        [],
        [SourceVersionMapping(existing_key, snapshot_id, "a" * 64)],
    ]
    repo.snapshot_query_results = [
        [],
        [SimpleNamespace(id=snapshot_id, snapshot_hash="a" * 64)],
    ]
    repo.persist_errors = [SourceSnapshotConstraintError("race"), None]

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(
            snapshot_item(existing_key, "a" * 64),
            snapshot_item(missing_key, "a" * 64),
        ),
    )

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "existing",
        "accepted",
    ]
    recovery_data = repo.persist_calls[1]
    assert recovery_data.snapshot_rows == []
    assert len(recovery_data.source_version_rows) == 1
    assert recovery_data.source_version_rows[0]["source_version_key"] == missing_key
    assert recovery_data.source_version_rows[0]["source_snapshot_id"] == snapshot_id
    assert db.rollback_count == 1
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_recovery_conflict_does_not_persist_missing_mappings():
    project_id, key = uuid4(), uuid4()
    service, db, repo = build_service(project_id)
    repo.version_query_results = [
        [],
        [SourceVersionMapping(key, uuid4(), "b" * 64)],
    ]
    repo.snapshot_query_results = [[], []]
    repo.persist_errors = [SourceSnapshotConstraintError("race")]

    with pytest.raises(SourceVersionConflictError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key",
            payload(snapshot_item(key, "a" * 64)),
        )

    assert len(repo.persist_calls) == 1
    assert db.rollback_count == 1
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_recovery_missing_snapshot_fails_without_retry_loop():
    service, db, repo = build_service(uuid4())
    repo.version_query_results = [[], []]
    repo.snapshot_query_results = [[], []]
    repo.persist_errors = [SourceSnapshotConstraintError("race")]

    with pytest.raises(SourceSnapshotServiceError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key",
            payload(snapshot_item(uuid4(), "a" * 64)),
        )

    assert len(repo.persist_calls) == 1
    assert len(repo.version_queries) == 2
    assert len(repo.snapshot_queries) == 2
    assert db.rollback_count == 1


@pytest.mark.asyncio
async def test_recovery_insert_second_race_uses_final_lookup_without_third_insert():
    project_id, first_key, second_key = uuid4(), uuid4(), uuid4()
    snapshot_id = uuid4()
    final_mappings = [
        SourceVersionMapping(first_key, snapshot_id, "a" * 64),
        SourceVersionMapping(second_key, snapshot_id, "a" * 64),
    ]
    service, db, repo = build_service(project_id)
    repo.version_query_results = [[], [], final_mappings]
    repo.snapshot_query_results = [
        [],
        [SimpleNamespace(id=snapshot_id, snapshot_hash="a" * 64)],
    ]
    repo.persist_errors = [
        SourceSnapshotConstraintError("first race"),
        SourceSnapshotConstraintError("second race"),
    ]

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(
            snapshot_item(first_key, "a" * 64),
            snapshot_item(second_key, "a" * 64),
        ),
    )

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "existing",
        "existing",
    ]
    assert len(repo.persist_calls) == 2
    assert len(repo.version_queries) == 3
    assert len(repo.snapshot_queries) == 2
    assert db.rollback_count == 2
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_recovery_insert_repository_failure_rolls_back_and_raises():
    snapshot_id = uuid4()
    service, db, repo = build_service(uuid4())
    repo.version_query_results = [[], []]
    repo.snapshot_query_results = [
        [],
        [SimpleNamespace(id=snapshot_id, snapshot_hash="a" * 64)],
    ]
    repo.persist_errors = [
        SourceSnapshotConstraintError("race"),
        SourceIntelligenceRepositoryError("recovery failed"),
    ]

    with pytest.raises(SourceSnapshotServiceError):
        await service.ingest_snapshot_metadata_batch(
            "raw-key",
            payload(snapshot_item(uuid4(), "a" * 64)),
        )

    assert len(repo.persist_calls) == 2
    assert db.rollback_count == 2
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_ingestion_key_resolution_delegates_to_project_service():
    project_id = uuid4()
    db = FakeDb()
    service = SourceSnapshotService(db)
    service.project_service.resolve_ingestion_key = AsyncMock(
        return_value=SimpleNamespace(project_id_fk=project_id)
    )

    resolved = await service._resolve_project_id_for_ingestion_key("raw-key")

    assert resolved == project_id
    service.project_service.resolve_ingestion_key.assert_awaited_once_with("raw-key")


@pytest.mark.asyncio
async def test_missing_or_revoked_shared_ingestion_key_is_invalid():
    service = SourceSnapshotService(FakeDb())
    service.project_service.resolve_ingestion_key = AsyncMock(return_value=None)

    with pytest.raises(InvalidSourceSnapshotIngestionKeyError):
        await service._resolve_project_id_for_ingestion_key("revoked-key")


@pytest.mark.asyncio
async def test_shared_ingestion_key_infrastructure_failure_is_service_error():
    service = SourceSnapshotService(FakeDb())
    service.project_service.resolve_ingestion_key = AsyncMock(
        side_effect=RuntimeError("database unavailable")
    )

    with pytest.raises(SourceSnapshotServiceError):
        await service._resolve_project_id_for_ingestion_key("raw-key")


def test_source_intelligence_has_no_direct_ingestion_key_query_ownership():
    assert not hasattr(service_module, "ThreadlineIngestionKey")
    assert not hasattr(service_module, "generate_hash_ingestion_key")


@pytest.mark.asyncio
async def test_postgresql_same_snapshot_race_recovers_missing_versions(
    db_session: AsyncSession,
    test_engine,
):
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with session_factory() as setup_session:
        project = ThreadlineProject(
            project_name="Concurrent Source Project",
            project_id=f"concurrent-source-{uuid4()}",
        )
        setup_session.add(project)
        await setup_session.commit()
        project_id = project.id

    first_key, second_key = uuid4(), uuid4()
    winner_snapshot_id = uuid4()
    service = SourceSnapshotService(db_session)
    service._resolve_project_id_for_ingestion_key = AsyncMock(return_value=project_id)
    original_persist = service.repository.persist_snapshot_batch
    first_persist = True

    async def persist_after_concurrent_winner(
        data: SourceSnapshotBatchPersistenceData,
    ) -> None:
        nonlocal first_persist
        if first_persist:
            first_persist = False
            async with session_factory() as winner_session:
                winner_repository = SourceIntelligenceRepository(winner_session)
                await winner_repository.persist_snapshot_batch(
                    SourceSnapshotBatchPersistenceData(
                        snapshot_rows=[
                            {
                                "id": winner_snapshot_id,
                                "project_id": project_id,
                                "snapshot_hash": "a" * 64,
                                "head_commit": HEAD_COMMIT,
                                "is_dirty": False,
                            }
                        ],
                        file_rows=[],
                        symbol_rows=[],
                        route_rows=[],
                        source_version_rows=[],
                    )
                )
                await winner_session.commit()
        await original_persist(data)

    service.repository.persist_snapshot_batch = persist_after_concurrent_winner

    result = await service.ingest_snapshot_metadata_batch(
        "raw-key",
        payload(
            snapshot_item(first_key, "a" * 64),
            snapshot_item(second_key, "a" * 64),
        ),
    )

    assert result.project_id == project_id
    assert [item.status for item in result.response.results] == [
        "accepted",
        "accepted",
    ]
    async with session_factory() as verification_session:
        verification_repository = SourceIntelligenceRepository(verification_session)
        snapshots = await verification_repository.get_snapshots_by_project_and_hashes(
            project_id=project_id,
            snapshot_hashes=["a" * 64],
        )
        mappings = (
            await verification_repository.get_source_versions_by_project_and_keys(
                project_id=project_id,
                source_version_keys=[first_key, second_key],
            )
        )

    assert [snapshot.id for snapshot in snapshots] == [winner_snapshot_id]
    assert {mapping.source_version_key for mapping in mappings} == {
        first_key,
        second_key,
    }
    assert {mapping.source_snapshot_id for mapping in mappings} == {winner_snapshot_id}
