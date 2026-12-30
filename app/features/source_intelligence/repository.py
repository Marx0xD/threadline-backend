# app/features/source_intelligence/repository.py

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
    SourceVersion,
)


class SourceIntelligenceRepositoryError(RuntimeError):
    pass


class SourceSnapshotConstraintError(SourceIntelligenceRepositoryError):
    pass


@dataclass(frozen=True, slots=True)
class SourceVersionMapping:
    source_version_key: uuid.UUID
    source_snapshot_id: uuid.UUID
    snapshot_hash: str


@dataclass(frozen=True, slots=True)
class SourceSnapshotBatchPersistenceData:
    snapshot_rows: list[dict]
    file_rows: list[dict]
    symbol_rows: list[dict]
    route_rows: list[dict]
    source_version_rows: list[dict]

    @property
    def has_writes(self) -> bool:
        return any(
            (
                self.snapshot_rows,
                self.file_rows,
                self.symbol_rows,
                self.route_rows,
                self.source_version_rows,
            )
        )


@dataclass(frozen=True, slots=True)
class SourceSymbolCreateData:
    symbol_type: str
    name: str
    qualified_name: str | None
    start_line: int | None
    end_line: int | None


@dataclass(frozen=True, slots=True)
class SourceRouteCreateData:
    method: str
    path: str
    handler: str | None
    start_line: int | None
    end_line: int | None


@dataclass(frozen=True, slots=True)
class SourceFileCreateData:
    relative_path: str
    file_hash: str
    language: str
    parse_status: str
    error: str | None
    symbols: list[SourceSymbolCreateData]
    routes: list[SourceRouteCreateData]


class SourceIntelligenceRepository:
    """
    Persistence layer for source intelligence snapshots.

    Responsibilities:
    - query source snapshots
    - create source snapshot records
    - create source file records
    - create source symbol records
    - create source route records

    Should not:
    - validate project keys
    - decide upload behavior
    - transform request schemas
    - contain business orchestration
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_snapshot_by_project_and_hash(
        self,
        project_id: uuid.UUID,
        snapshot_hash: str,
    ) -> SourceSnapshot | None:
        """
        Return an existing source snapshot for a project and snapshot hash.
        """
        try:
            query = (
                select(SourceSnapshot)
                .options(
                    selectinload(SourceSnapshot.source_files).selectinload(
                        SourceFile.source_symbols
                    ),
                    selectinload(SourceSnapshot.source_files).selectinload(
                        SourceFile.source_routes
                    ),
                )
                .where(SourceSnapshot.project_id == project_id)
                .where(SourceSnapshot.snapshot_hash == snapshot_hash)
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to retrieve source snapshot"
            ) from exc

    async def get_source_versions_by_project_and_keys(
        self,
        project_id: uuid.UUID,
        source_version_keys: list[uuid.UUID],
    ) -> list[SourceVersionMapping]:
        if not source_version_keys:
            return []

        try:
            query = (
                select(
                    SourceVersion.source_version_key,
                    SourceVersion.source_snapshot_id,
                    SourceSnapshot.snapshot_hash,
                )
                .join(
                    SourceSnapshot,
                    SourceSnapshot.id == SourceVersion.source_snapshot_id,
                )
                .where(SourceVersion.project_id == project_id)
                .where(SourceVersion.source_version_key.in_(source_version_keys))
            )
            result = await self.db.execute(query)
            return [
                SourceVersionMapping(
                    source_version_key=row.source_version_key,
                    source_snapshot_id=row.source_snapshot_id,
                    snapshot_hash=row.snapshot_hash,
                )
                for row in result
            ]
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to retrieve source version mappings"
            ) from exc

    async def get_snapshots_by_project_and_hashes(
        self,
        project_id: uuid.UUID,
        snapshot_hashes: list[str],
    ) -> list[SourceSnapshot]:
        if not snapshot_hashes:
            return []

        try:
            query = (
                select(SourceSnapshot)
                .where(SourceSnapshot.project_id == project_id)
                .where(SourceSnapshot.snapshot_hash.in_(snapshot_hashes))
            )
            result = await self.db.execute(query)
            return list(result.scalars().all())
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to retrieve source snapshots"
            ) from exc

    async def get_symbol_by_project_and_id(
        self,
        *,
        project_id: uuid.UUID,
        symbol_id: uuid.UUID,
    ) -> SourceSymbol | None:
        try:
            query = (
                select(SourceSymbol)
                .join(
                    SourceFile,
                    SourceFile.id == SourceSymbol.source_file_id,
                )
                .join(
                    SourceSnapshot,
                    SourceSnapshot.id == SourceFile.source_snapshot_id,
                )
                .where(
                    SourceSymbol.id == symbol_id,
                    SourceSnapshot.project_id == project_id,
                )
                .options(
                    selectinload(SourceSymbol.source_file).selectinload(
                        SourceFile.source_snapshot
                    )
                )
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to retrieve source symbol by project and ID"
            ) from exc

    async def persist_snapshot_batch(
        self,
        data: SourceSnapshotBatchPersistenceData,
    ) -> None:
        """Persist one complete source batch with at most one insert per table."""
        try:
            if data.snapshot_rows:
                await self.db.execute(insert(SourceSnapshot), data.snapshot_rows)
            if data.file_rows:
                await self.db.execute(insert(SourceFile), data.file_rows)
            if data.symbol_rows:
                await self.db.execute(insert(SourceSymbol), data.symbol_rows)
            if data.route_rows:
                await self.db.execute(insert(SourceRoute), data.route_rows)
            if data.source_version_rows:
                await self.db.execute(insert(SourceVersion), data.source_version_rows)
        except IntegrityError as exc:
            raise SourceSnapshotConstraintError(
                "Failed to persist source snapshot batch due to a constraint violation"
            ) from exc
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to persist source snapshot batch"
            ) from exc

    async def create_source_snapshot(
        self,
        project_id: uuid.UUID,
        snapshot_hash: str,
        head_commit: str | None,
        is_dirty: bool,
    ) -> SourceSnapshot:
        """
        Create a SourceSnapshot record.
        """
        try:
            snapshot = SourceSnapshot(
                snapshot_hash=snapshot_hash,
                project_id=project_id,
                head_commit=head_commit,
                is_dirty=is_dirty,
            )
            self.db.add(snapshot)
            await self.db.flush()

            return snapshot
        except IntegrityError as exc:
            raise SourceSnapshotConstraintError(
                "Failed to create source snapshot due to a database "
                "constraint violation"
            ) from exc
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to create source snapshot"
            ) from exc

    async def create_source_file(
        self,
        source_snapshot_id: uuid.UUID,
        relative_path: str,
        file_hash: str,
        language: str,
        parse_status: str,
        error: str | None,
    ) -> SourceFile:
        """
        Create a SourceFile record.
        """

        try:
            source_file = SourceFile(
                source_snapshot_id=source_snapshot_id,
                relative_path=relative_path,
                file_hash=file_hash,
                language=language,
                parse_status=parse_status,
                error=error,
            )
            self.db.add(source_file)
            await self.db.flush()

            return source_file
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to create source file"
            ) from exc

    async def create_source_symbol(
        self,
        source_file_id: uuid.UUID,
        symbol_type: str,
        name: str,
        qualified_name: str | None,
        start_line: int | None,
        end_line: int | None,
    ) -> SourceSymbol:
        """
        Create a SourceSymbol record.
        """
        try:
            source_symbol = SourceSymbol(
                source_file_id=source_file_id,
                symbol_type=symbol_type,
                name=name,
                qualified_name=qualified_name,
                start_line=start_line,
                end_line=end_line,
            )
            self.db.add(source_symbol)
            await self.db.flush()

            return source_symbol
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to create source symbol"
            ) from exc

    async def create_source_route(
        self,
        source_file_id: uuid.UUID,
        method: str,
        path: str,
        handler: str | None,
        start_line: int | None,
        end_line: int | None,
    ) -> SourceRoute:
        """
        Create a SourceRoute record.
        """
        try:
            source_route = SourceRoute(
                source_file_id=source_file_id,
                method=method,
                path=path,
                handler=handler,
                start_line=start_line,
                end_line=end_line,
            )
            self.db.add(source_route)
            await self.db.flush()

            return source_route
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to create source route"
            ) from exc

    async def create_files_with_children_for_snapshot(
        self,
        source_snapshot_id: uuid.UUID,
        files: list[SourceFileCreateData],
    ) -> list[SourceFile]:
        try:
            source_files: list[SourceFile] = []

            for file_data in files:
                source_file = SourceFile(
                    source_snapshot_id=source_snapshot_id,
                    relative_path=file_data.relative_path,
                    file_hash=file_data.file_hash,
                    language=file_data.language,
                    parse_status=file_data.parse_status,
                    error=file_data.error,
                    source_symbols=[
                        SourceSymbol(
                            symbol_type=symbol.symbol_type,
                            name=symbol.name,
                            qualified_name=symbol.qualified_name,
                            start_line=symbol.start_line,
                            end_line=symbol.end_line,
                        )
                        for symbol in file_data.symbols
                    ],
                    source_routes=[
                        SourceRoute(
                            method=route.method,
                            path=route.path,
                            handler=route.handler,
                            start_line=route.start_line,
                            end_line=route.end_line,
                        )
                        for route in file_data.routes
                    ],
                )
                source_files.append(source_file)

            self.db.add_all(source_files)
            await self.db.flush()
            return source_files
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to create source files and metadata"
            ) from exc

    async def get_snapshot_by_project_and_source_version_key(
        self,
        *,
        project_id: uuid.UUID,
        source_version_key: uuid.UUID,
    ) -> SourceSnapshot | None:
        try:
            query = (
                select(SourceSnapshot)
                .join(
                    SourceVersion,
                    SourceVersion.source_snapshot_id == SourceSnapshot.id,
                )
                .where(
                    SourceVersion.source_version_key == source_version_key,
                    SourceVersion.project_id == project_id,
                    SourceSnapshot.project_id == project_id,
                )
                .options(
                    selectinload(SourceSnapshot.source_files).selectinload(
                        SourceFile.source_symbols
                    ),
                    selectinload(SourceSnapshot.source_files).selectinload(
                        SourceFile.source_routes
                    ),
                )
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise SourceIntelligenceRepositoryError(
                "Failed to retrieve source snapshot by source-version key"
            ) from exc
