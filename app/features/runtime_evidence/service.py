import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.ingestion.models import RawRuntimeEvent
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository


class RuntimeEvidenceService:
    def __init__(self, db: AsyncSession) -> None:
        self.repository = RuntimeEvidenceRepository(db)

    async def get_events_by_project_and_flow_id(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> list[RawRuntimeEvent]:
        return await self.repository.events_by_project_and_flow_id(
            project_id=project_id,
            flow_id=flow_id,
        )

    async def get_events_by_project_and_correlation_id(
        self,
        *,
        project_id: uuid.UUID,
        correlation_id: str,
    ) -> list[RawRuntimeEvent]:
        return await self.repository.events_by_project_and_correlation_id(
            project_id=project_id,
            correlation_id=correlation_id,
        )

    async def get_recent_flows_by_project_id(
        self,
        *,
        project_id: uuid.UUID,
    ) -> list[dict[str, Any]]:
        return await self.repository.recent_flows_by_project_id(
            project_id=project_id
        )

    async def get_error_events_by_project_and_flow_id(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> list[RawRuntimeEvent]:
        return await self.repository.error_events_by_project_and_flow_id(
            project_id=project_id,
            flow_id=flow_id,
        )


RunTImeEvidenceQueryService = RuntimeEvidenceService
