import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.ingestion.models import RawRuntimeEvent
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository


class RuntimeEvidenceService:
    def __init__(self, db: AsyncSession) -> None:
        self.repository = RuntimeEvidenceRepository(db)

    async def get_events_by_flow_id(
        self,
        flow_id: str,
    ) -> list[RawRuntimeEvent]:
        events = await self.repository.events_by_flow_id(flow_id=flow_id)
        return events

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

    async def get_events_by_correlation_id(
        self,
        correlation_id: str,
    ) -> list[RawRuntimeEvent]:
        events = await self.repository.events_by_corr_id(
            correlation_id=correlation_id,
        )
        return events

    async def get_recent_flows(self) -> list[dict[str, Any]]:
        events = await self.repository.get_recent_flows()
        return events

    async def get_error_events_by_flow_id(
        self,
        flow_id: str,
    ) -> list[RawRuntimeEvent]:
        events = await self.repository.get_error_events_by_flow_id(flow_id=flow_id)
        return events


RunTImeEvidenceQueryService = RuntimeEvidenceService
