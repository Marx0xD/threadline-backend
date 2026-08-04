import uuid

from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import SourceLinkRepository


class SourceLinkQueryService:
    def __init__(
        self,
        *,
        repository: SourceLinkRepository,
    ) -> None:
        self.repository = repository

    async def get_by_project_and_flow_id(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> SourceLink | None:
        return await self.repository.get_by_project_and_flow_id(
            project_id=project_id,
            flow_id=flow_id,
        )
