# app/features/source_intelligence/service.py

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.source_intelligence.models import SourceSnapshot
from app.features.source_intelligence.repository import (
    SourceFileCreateData,
    SourceIntelligenceRepository,
    SourceIntelligenceRepositoryError,
    SourceRouteCreateData,
    SourceSnapshotConstraintError,
    SourceSymbolCreateData,
)
from app.features.source_intelligence.schemas import (
    SourceFilePayload,
    SourceSnapshotUploadRequest,
    SourceSnapshotUploadResponse,
)
from app.features.threadline_project.models import ThreadlineIngestionKey
from app.features.threadline_project.utils.hash_ingestion_key import (
    generate_hash_ingestion_key,
)


class SourceSnapshotServiceError(RuntimeError):
    pass


class InvalidSourceSnapshotIngestionKeyError(RuntimeError):
    pass


class SourceSnapshotService:
    def __init__(
        self,
        db: AsyncSession,
    ) -> None:
        self.db = db
        self.repository = SourceIntelligenceRepository(db)

    async def ingest_snapshot_metadata(
        self,
        raw_ingestion_key: str,
        payload: SourceSnapshotUploadRequest,
    ) -> SourceSnapshotUploadResponse:
        try:
            project_id = await self._resolve_project_id_for_ingestion_key(
                raw_ingestion_key
            )
        except InvalidSourceSnapshotIngestionKeyError:
            raise
        except SQLAlchemyError as exc:
            await self.db.rollback()
            raise SourceSnapshotServiceError(
                "Failed to ingest source snapshot"
            ) from exc

        try:
            existing_snapshot = await self.repository.get_snapshot_by_project_and_hash(
                project_id=project_id,
                snapshot_hash=payload.snapshot_hash,
            )
            if existing_snapshot is not None:
                return self._build_upload_response(
                    snapshot=existing_snapshot,
                    project_id=project_id,
                    payload=payload,
                    status="existing",
                )

            snapshot = await self.repository.create_source_snapshot(
                project_id=project_id,
                snapshot_hash=payload.snapshot_hash,
                head_commit=payload.head_commit,
                is_dirty=payload.is_dirty,
            )
            file_data = self._build_file_create_data(payload.files)
            await self.repository.create_files_with_children_for_snapshot(
                source_snapshot_id=snapshot.id,
                files=file_data,
            )
            await self.db.commit()

            return self._build_upload_response(
                snapshot=snapshot,
                project_id=project_id,
                payload=payload,
                status="accepted",
            )
        except SourceSnapshotConstraintError as exc:
            return await self._handle_snapshot_constraint_error(
                exc=exc,
                project_id=project_id,
                payload=payload,
            )
        except SourceIntelligenceRepositoryError as exc:
            await self.db.rollback()
            raise SourceSnapshotServiceError(
                "Failed to ingest source snapshot"
            ) from exc
        except SQLAlchemyError as exc:
            await self.db.rollback()
            raise SourceSnapshotServiceError(
                "Failed to ingest source snapshot"
            ) from exc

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
                "Failed to ingest source snapshot"
            ) from exc

    async def _resolve_project_id_for_ingestion_key(
        self,
        raw_ingestion_key: str,
    ) -> uuid.UUID:
        key_hash = generate_hash_ingestion_key(raw_ingestion_key)
        query = (
            select(ThreadlineIngestionKey.project_id_fk)
            .where(ThreadlineIngestionKey.key_hash == key_hash)
            .where(ThreadlineIngestionKey.revoked_at.is_(None))
        )
        result = await self.db.execute(query)
        project_id = result.scalar_one_or_none()

        if project_id is None:
            raise InvalidSourceSnapshotIngestionKeyError(
                "Invalid or revoked source snapshot ingestion key"
            )

        return project_id

    async def _handle_snapshot_constraint_error(
        self,
        exc: SourceSnapshotConstraintError,
        project_id: uuid.UUID,
        payload: SourceSnapshotUploadRequest,
    ) -> SourceSnapshotUploadResponse:
        await self.db.rollback()
        try:
            existing_snapshot = await self.repository.get_snapshot_by_project_and_hash(
                project_id=project_id,
                snapshot_hash=payload.snapshot_hash,
            )
        except SourceIntelligenceRepositoryError as lookup_exc:
            raise SourceSnapshotServiceError(
                "Failed to ingest source snapshot"
            ) from lookup_exc

        if existing_snapshot is not None:
            return self._build_upload_response(
                snapshot=existing_snapshot,
                project_id=project_id,
                payload=payload,
                status="existing",
            )

        raise SourceSnapshotServiceError(
            "Failed to ingest source snapshot"
        ) from exc

    @staticmethod
    def _build_file_create_data(
        files: list[SourceFilePayload],
    ) -> list[SourceFileCreateData]:
        return [
            SourceFileCreateData(
                relative_path=file_payload.relative_path,
                file_hash=file_payload.file_hash,
                language=file_payload.language,
                parse_status=file_payload.parse_status,
                error=file_payload.error,
                symbols=[
                    SourceSymbolCreateData(
                        symbol_type=symbol.symbol_type,
                        name=symbol.name,
                        qualified_name=symbol.qualified_name,
                        start_line=symbol.start_line,
                        end_line=symbol.end_line,
                    )
                    for symbol in file_payload.symbols
                ],
                routes=[
                    SourceRouteCreateData(
                        method=route.http_method,
                        path=route.route_path,
                        handler=route.handler_name,
                        start_line=route.start_line,
                        end_line=route.end_line,
                    )
                    for route in file_payload.routes
                ],
            )
            for file_payload in files
        ]

    @staticmethod
    def _build_upload_response(
        snapshot: SourceSnapshot,
        project_id: uuid.UUID,
        payload: SourceSnapshotUploadRequest,
        status: Literal["accepted", "existing"],
    ) -> SourceSnapshotUploadResponse:
        file_count = len(payload.files)
        symbol_count = sum(
            len(file_payload.symbols)
            for file_payload in payload.files
        )
        route_count = sum(
            len(file_payload.routes)
            for file_payload in payload.files
        )

        return SourceSnapshotUploadResponse(
            snapshot_id=snapshot.id,
            project_id=project_id,
            snapshot_hash=payload.snapshot_hash,
            status=status,
            file_count=file_count,
            symbol_count=symbol_count,
            route_count=route_count,
        )


SourceIntelligenceService = SourceSnapshotService
