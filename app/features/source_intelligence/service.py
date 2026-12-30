from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.source_intelligence.models import SourceSnapshot
from app.features.source_intelligence.repository import (
    SourceIntelligenceRepository,
    SourceIntelligenceRepositoryError,
    SourceSnapshotBatchPersistenceData,
    SourceSnapshotConstraintError,
)
from app.features.source_intelligence.schemas import (
    SnapshotResolution,
    SourceSnapshotBatchResultItem,
    SourceSnapshotBatchUploadRequest,
    SourceSnapshotBatchUploadResponse,
    SourceSnapshotUploadItem,
)
from app.features.threadline_project.service import ThreadlineProjectService


class SourceSnapshotServiceError(RuntimeError):
    pass


class InvalidSourceSnapshotIngestionKeyError(RuntimeError):
    pass


class SourceVersionConflictError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SourceSnapshotBatchIngestionResult:
    project_id: uuid.UUID
    response: SourceSnapshotBatchUploadResponse
    created_source_symbol_ids: tuple[uuid.UUID, ...] = ()


class SourceSnapshotService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = SourceIntelligenceRepository(db)
        self.project_service = ThreadlineProjectService(db)

    async def ingest_snapshot_metadata_batch(
        self,
        raw_ingestion_key: str,
        payload: SourceSnapshotBatchUploadRequest,
    ) -> SourceSnapshotBatchIngestionResult:
        """Persist a validated source batch atomically using set-based database work."""
        try:
            project_id = await self._resolve_project_id_for_ingestion_key(
                raw_ingestion_key
            )
            unique_items = self._deduplicate_batch_items(payload.snapshots)
            source_version_keys = [item.source_version_key for item in unique_items]
            snapshot_hashes = list(
                dict.fromkeys(item.snapshot_hash for item in unique_items)
            )
            version_mappings = (
                await self.repository.get_source_versions_by_project_and_keys(
                    project_id=project_id,
                    source_version_keys=source_version_keys,
                )
            )
            snapshots = await self.repository.get_snapshots_by_project_and_hashes(
                project_id=project_id,
                snapshot_hashes=snapshot_hashes,
            )
        except InvalidSourceSnapshotIngestionKeyError:
            raise
        except SourceSnapshotServiceError:
            await self.db.rollback()
            raise
        except (SourceIntelligenceRepositoryError, SQLAlchemyError) as exc:
            await self.db.rollback()
            raise SourceSnapshotServiceError(
                "Failed to ingest source snapshots"
            ) from exc

        mapping_by_key = {
            mapping.source_version_key: mapping for mapping in version_mappings
        }
        snapshot_id_by_hash = {
            snapshot.snapshot_hash: snapshot.id for snapshot in snapshots
        }
        result_by_key: dict[uuid.UUID, Literal["accepted", "existing"]] = {}
        new_items_by_hash: dict[str, SourceSnapshotUploadItem] = {}
        new_version_targets: dict[uuid.UUID, uuid.UUID] = {}

        for item in unique_items:
            mapping = mapping_by_key.get(item.source_version_key)
            if mapping is not None:
                if mapping.snapshot_hash != item.snapshot_hash:
                    raise SourceVersionConflictError(
                        "source_version_key is already mapped to a different snapshot hash"
                    )
                result_by_key[item.source_version_key] = "existing"
                continue

            snapshot_id = snapshot_id_by_hash.get(item.snapshot_hash)
            if snapshot_id is None:
                snapshot_id = uuid.uuid4()
                snapshot_id_by_hash[item.snapshot_hash] = snapshot_id
                new_items_by_hash[item.snapshot_hash] = item

            new_version_targets[item.source_version_key] = snapshot_id
            result_by_key[item.source_version_key] = "accepted"

        batch_data = self._build_batch_persistence_data(
            project_id=project_id,
            new_items_by_hash=new_items_by_hash,
            new_version_targets=new_version_targets,
        )
        try:
            if batch_data.has_writes:
                await self.repository.persist_snapshot_batch(batch_data)
                await self.db.commit()
        except SourceSnapshotConstraintError as exc:
            response = await self._recover_batch_constraint_race(
                exc=exc,
                project_id=project_id,
                payload=payload,
                source_version_keys=source_version_keys,
                snapshot_hashes=snapshot_hashes,
            )

            return SourceSnapshotBatchIngestionResult(
                project_id=project_id,
                response=response,
            )
        except (SourceIntelligenceRepositoryError, SQLAlchemyError) as exc:
            await self.db.rollback()
            raise SourceSnapshotServiceError(
                "Failed to ingest source snapshots"
            ) from exc

        response = SourceSnapshotBatchUploadResponse(
            results=[
                SourceSnapshotBatchResultItem(
                    source_version_key=item.source_version_key,
                    snapshot_hash=item.snapshot_hash,
                    status=result_by_key[item.source_version_key],
                )
                for item in payload.snapshots
            ]
        )

        return SourceSnapshotBatchIngestionResult(
            project_id=project_id,
            response=response,
            created_source_symbol_ids=tuple(
                row["id"] for row in batch_data.symbol_rows
            ),
        )

    async def get_snapshot_by_project_id_and_hash(
        self,
        project_id: uuid.UUID,
        snapshot_hash: str,
    ) -> SourceSnapshot | None:
        try:
            return await self.repository.get_snapshot_by_project_and_hash(
                project_id=project_id,
                snapshot_hash=snapshot_hash,
            )
        except SourceIntelligenceRepositoryError as exc:
            raise SourceSnapshotServiceError(
                "Failed to retrieve source snapshot"
            ) from exc

    async def _resolve_project_id_for_ingestion_key(
        self,
        raw_ingestion_key: str,
    ) -> uuid.UUID:
        try:
            ingestion_key = await self.project_service.resolve_ingestion_key(
                raw_ingestion_key
            )
        except (RuntimeError, SQLAlchemyError) as exc:
            raise SourceSnapshotServiceError(
                "Failed to resolve source snapshot ingestion key"
            ) from exc

        if ingestion_key is None:
            raise InvalidSourceSnapshotIngestionKeyError(
                "Invalid or revoked source snapshot ingestion key"
            )
        return ingestion_key.project_id_fk

    @staticmethod
    def _deduplicate_batch_items(
        items: list[SourceSnapshotUploadItem],
    ) -> list[SourceSnapshotUploadItem]:
        unique_items: list[SourceSnapshotUploadItem] = []
        items_by_key: dict[uuid.UUID, SourceSnapshotUploadItem] = {}
        for item in items:
            existing = items_by_key.get(item.source_version_key)
            if existing is None:
                items_by_key[item.source_version_key] = item
                unique_items.append(item)
            elif existing.snapshot_hash != item.snapshot_hash:
                raise SourceVersionConflictError(
                    "source_version_key appears with different snapshot hashes"
                )
        return unique_items

    @staticmethod
    def _build_batch_persistence_data(
        *,
        project_id: uuid.UUID,
        new_items_by_hash: dict[str, SourceSnapshotUploadItem],
        new_version_targets: dict[uuid.UUID, uuid.UUID],
    ) -> SourceSnapshotBatchPersistenceData:
        snapshot_rows: list[dict] = []
        file_rows: list[dict] = []
        symbol_rows: list[dict] = []
        route_rows: list[dict] = []

        for snapshot_hash, item in new_items_by_hash.items():
            snapshot_id = new_version_targets[item.source_version_key]
            snapshot_rows.append(
                {
                    "id": snapshot_id,
                    "project_id": project_id,
                    "snapshot_hash": snapshot_hash,
                    "head_commit": item.head_commit,
                    "is_dirty": item.is_dirty,
                }
            )
            for source_file in item.files:
                source_file_id = uuid.uuid4()
                file_rows.append(
                    {
                        "id": source_file_id,
                        "source_snapshot_id": snapshot_id,
                        "relative_path": source_file.relative_path,
                        "file_hash": source_file.file_hash,
                        "language": source_file.language,
                        "parse_status": source_file.parse_status,
                        "error": source_file.error,
                    }
                )
                symbol_rows.extend(
                    {
                        "id": uuid.uuid4(),
                        "source_file_id": source_file_id,
                        "symbol_type": symbol.symbol_type,
                        "name": symbol.name,
                        "qualified_name": symbol.qualified_name,
                        "start_line": symbol.start_line,
                        "end_line": symbol.end_line,
                    }
                    for symbol in source_file.symbols
                )
                route_rows.extend(
                    {
                        "id": uuid.uuid4(),
                        "source_file_id": source_file_id,
                        "method": route.http_method,
                        "path": route.route_path,
                        "handler": route.handler_name,
                        "start_line": route.start_line,
                        "end_line": route.end_line,
                    }
                    for route in source_file.routes
                )

        return SourceSnapshotBatchPersistenceData(
            snapshot_rows=snapshot_rows,
            file_rows=file_rows,
            symbol_rows=symbol_rows,
            route_rows=route_rows,
            source_version_rows=[
                {
                    "id": uuid.uuid4(),
                    "project_id": project_id,
                    "source_snapshot_id": snapshot_id,
                    "source_version_key": source_version_key,
                }
                for source_version_key, snapshot_id in new_version_targets.items()
            ],
        )

    async def _recover_batch_constraint_race(
        self,
        *,
        exc: SourceSnapshotConstraintError,
        project_id: uuid.UUID,
        payload: SourceSnapshotBatchUploadRequest,
        source_version_keys: list[uuid.UUID],
        snapshot_hashes: list[str],
    ) -> SourceSnapshotBatchUploadResponse:
        await self.db.rollback()
        try:
            mappings = await self.repository.get_source_versions_by_project_and_keys(
                project_id=project_id,
                source_version_keys=source_version_keys,
            )
            snapshots = await self.repository.get_snapshots_by_project_and_hashes(
                project_id=project_id,
                snapshot_hashes=snapshot_hashes,
            )
        except (SourceIntelligenceRepositoryError, SQLAlchemyError) as lookup_exc:
            raise SourceSnapshotServiceError(
                "Failed to recover source snapshot batch"
            ) from lookup_exc

        mapping_by_key = {mapping.source_version_key: mapping for mapping in mappings}
        snapshot_id_by_hash = {
            snapshot.snapshot_hash: snapshot.id for snapshot in snapshots
        }
        result_by_key: dict[uuid.UUID, Literal["accepted", "existing"]] = {}
        missing_version_targets: dict[uuid.UUID, uuid.UUID] = {}

        for item in self._deduplicate_batch_items(payload.snapshots):
            mapping = mapping_by_key.get(item.source_version_key)
            if mapping is not None:
                if mapping.snapshot_hash != item.snapshot_hash:
                    raise SourceVersionConflictError(
                        "source_version_key is already mapped to a different "
                        "snapshot hash"
                    ) from exc
                result_by_key[item.source_version_key] = "existing"
                continue

            snapshot_id = snapshot_id_by_hash.get(item.snapshot_hash)
            if snapshot_id is None:
                raise SourceSnapshotServiceError(
                    "Failed to ingest source snapshots"
                ) from exc

            missing_version_targets[item.source_version_key] = snapshot_id
            result_by_key[item.source_version_key] = "accepted"

        if missing_version_targets:
            recovery_data = self._build_batch_persistence_data(
                project_id=project_id,
                new_items_by_hash={},
                new_version_targets=missing_version_targets,
            )
            try:
                await self.repository.persist_snapshot_batch(recovery_data)
                await self.db.commit()
            except SourceSnapshotConstraintError as recovery_exc:
                await self.db.rollback()
                return await self._finalize_recovery_after_second_race(
                    exc=recovery_exc,
                    project_id=project_id,
                    payload=payload,
                    source_version_keys=source_version_keys,
                )
            except (SourceIntelligenceRepositoryError, SQLAlchemyError) as recovery_exc:
                await self.db.rollback()
                raise SourceSnapshotServiceError(
                    "Failed to recover source snapshot batch"
                ) from recovery_exc

        return SourceSnapshotBatchUploadResponse(
            results=[
                SourceSnapshotBatchResultItem(
                    source_version_key=item.source_version_key,
                    snapshot_hash=item.snapshot_hash,
                    status=result_by_key[item.source_version_key],
                )
                for item in payload.snapshots
            ]
        )

    async def _finalize_recovery_after_second_race(
        self,
        *,
        exc: SourceSnapshotConstraintError,
        project_id: uuid.UUID,
        payload: SourceSnapshotBatchUploadRequest,
        source_version_keys: list[uuid.UUID],
    ) -> SourceSnapshotBatchUploadResponse:
        try:
            mappings = await self.repository.get_source_versions_by_project_and_keys(
                project_id=project_id,
                source_version_keys=source_version_keys,
            )
        except (SourceIntelligenceRepositoryError, SQLAlchemyError) as lookup_exc:
            raise SourceSnapshotServiceError(
                "Failed to recover source snapshot batch"
            ) from lookup_exc

        mapping_by_key = {mapping.source_version_key: mapping for mapping in mappings}
        results: list[SourceSnapshotBatchResultItem] = []
        for item in payload.snapshots:
            mapping = mapping_by_key.get(item.source_version_key)
            if mapping is None:
                raise SourceSnapshotServiceError(
                    "Failed to ingest source snapshots"
                ) from exc
            if mapping.snapshot_hash != item.snapshot_hash:
                raise SourceVersionConflictError(
                    "source_version_key is already mapped to a different snapshot hash"
                ) from exc
            results.append(
                SourceSnapshotBatchResultItem(
                    source_version_key=item.source_version_key,
                    snapshot_hash=item.snapshot_hash,
                    status="existing",
                )
            )

        return SourceSnapshotBatchUploadResponse(results=results)

    async def resolve_snapshot_by_source_version(
        self,
        *,
        project_id: uuid.UUID,
        source_version_key: uuid.UUID | None,
    ) -> SnapshotResolution:

        if source_version_key is None:
            return SnapshotResolution(
                status="missing_key",
                source_version_key=None,
                snapshot=None,
            )

        snapshot = await self.repository.get_snapshot_by_project_and_source_version_key(
            project_id=project_id,
            source_version_key=source_version_key,
        )

        if snapshot is None:
            return SnapshotResolution(
                status="waiting_snapshot",
                source_version_key=source_version_key,
                snapshot=None,
            )
        if snapshot.project_id != project_id:
            return SnapshotResolution(
                status="conflict",
                source_version_key=source_version_key,
                snapshot=None,
            )

        return SnapshotResolution(
            status="resolved",
            source_version_key=source_version_key,
            snapshot=snapshot,
        )


SourceIntelligenceService = SourceSnapshotService
