import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.flow_reconstruction.repository import ReconstructedFlowCaseRepository


class FlowReconstructionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ReconstructedFlowCaseRepository(db)

    async def _start_write_transaction(self) -> None:
        """End an autobegun read transaction before opening a write transaction.

        Reconstruction reads runtime evidence and then persists a case using the
        same request-scoped session. SQLAlchemy automatically begins a
        transaction for that read, so opening ``session.begin()`` immediately
        afterwards raises ``InvalidRequestError``. Committing a read-only
        transaction is safe and keeps the write transaction boundary explicit.
        """
        if self.db.in_transaction():
            await self.db.commit()

    async def persist_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        service_name: str | None,
        environment: str | None,
        terminal_state: str,
        started_at: datetime | None,
        completed_at: datetime | None,
        duration_ms: int | None,
        http_method: str | None,
        http_route: str | None,
        http_status_code: int | None,
        has_error: bool,
        error_count: int,
        db_query_count: int | None,
        db_duration_ms: int | None,
        reconstruction_version: int,
        evidence_event_count: int,
        evidence_hash: str,
        case_file: dict[str, Any],
        case_metadata: dict[str, Any] | None = None,
    ) -> ReconstructedFlowCase:
        await self._start_write_transaction()
        async with self.db.begin():
            return await self.repository.persist_case(
                project_id=project_id,
                flow_id=flow_id,
                service_name=service_name,
                environment=environment,
                terminal_state=terminal_state,
                started_at=started_at,
                completed_at=completed_at,
                duration_ms=duration_ms,
                http_method=http_method,
                http_route=http_route,
                http_status_code=http_status_code,
                has_error=has_error,
                error_count=error_count,
                db_query_count=db_query_count,
                db_duration_ms=db_duration_ms,
                reconstruction_version=reconstruction_version,
                evidence_event_count=evidence_event_count,
                evidence_hash=evidence_hash,
                case_file=case_file,
                case_metadata=case_metadata,
            )

    async def get_case_by_project_and_flow(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> ReconstructedFlowCase | None:
        return await self.repository.get_case_by_project_and_flow(
            project_id=project_id,
            flow_id=flow_id,
        )

    async def get_cases_by_project_and_flow_ids(
        self,
        *,
        project_id: uuid.UUID,
        flow_ids: list[str],
    ) -> list[ReconstructedFlowCase]:
        return await self.repository.get_cases_by_project_and_flow_ids(
            project_id=project_id,
            flow_ids=flow_ids,
        )

    async def list_cases_by_project_id(
        self,
        *,
        project_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReconstructedFlowCase]:
        return await self.repository.list_cases_by_project_id(
            project_id=project_id,
            limit=limit,
            offset=offset,
        )

    async def get_case_by_flow_id(
        self,
        *,
        flow_id: str,
    ) -> ReconstructedFlowCase | None:
        return await self.repository.get_case_by_flow_id(flow_id=flow_id)

    async def update_case(
        self,
        *,
        case_id: uuid.UUID,
        updates: dict[str, Any],
    ) -> ReconstructedFlowCase | None:
        await self._start_write_transaction()
        async with self.db.begin():
            return await self.repository.update_case(
                case_id=case_id,
                updates=updates,
            )

    async def upsert_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        values: dict[str, Any],
    ) -> ReconstructedFlowCase:
        await self._start_write_transaction()
        async with self.db.begin():
            return await self.repository.upsert_case(
                project_id=project_id,
                flow_id=flow_id,
                values=values,
            )

    async def delete_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> bool:
        await self._start_write_transaction()
        async with self.db.begin():
            return await self.repository.delete_case(
                project_id=project_id,
                flow_id=flow_id,
            )


ReconstructedFlowCaseService = FlowReconstructionService
