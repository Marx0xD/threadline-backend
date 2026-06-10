from app.features.runtime_evidence.repository import RuntimeEvidenceRepository
class RunTImeEvidenceQueryService:
    def __init__(self):
        self.runtime_evidence_repo = RuntimeEvidenceRepository()

    async def get_events_by_flow_id(self,flow_id:str):
        events = self.runtime_evidence_repo.events_by_flow_id(flow_id=flow_id)
        return events
    
    async def get_events_by_correlation_id(self,correlation_id:str):
        pass
    async def get_recent_flows(self):
        pass
    def get_error_events_by_flow_id(self, flow_id: str):
        pass
