from app.features.ingestion.models import RawRuntimeEvent
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository
from sqlalchemy.ext.asyncio import AsyncSession
class RunTImeEvidenceQueryService:
    def __init__(self):
        self.runtime_evidence_repo = RuntimeEvidenceRepository()

    async def get_events_by_flow_id(self, db: AsyncSession,flow_id:str)->list[RawRuntimeEvent]:
        events =await self.runtime_evidence_repo.events_by_flow_id(flow_id=flow_id,db=db)
        return events
    
    async def get_events_by_correlation_id(self,db: AsyncSession,correlation_id:str):
        events = await self.runtime_evidence_repo.events_by_corr_id(correlation_id=correlation_id,db=db)
        return events
    async def get_recent_flows(self,db:AsyncSession):
        events = await self.runtime_evidence_repo.get_recent_flows(db=db)
        return events
    async def get_error_events_by_flow_id(self, db: AsyncSession,flow_id: str)->list[RawRuntimeEvent]:
        events = await self.runtime_evidence_repo.get_error_events_by_flow_id(db=db,flow_id=flow_id)
        return events
