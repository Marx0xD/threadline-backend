import uuid

from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import SourceLinkRepository
from app.features.source_linking.service import SourceLinkingService


class SourceLinkingCoordinator:
    """
    Coordinate source linking when either side becomes available.

    Arrival paths:
    - reconstructed flow case becomes ready;
    - source snapshot becomes ready.
    """

    def __init__(
        self,
        *,
        source_linking_service: SourceLinkingService,
        source_link_repository: SourceLinkRepository,
    ) -> None:
        self.source_linking_service = source_linking_service
        self.source_link_repository = source_link_repository

    async def handle_reconstructed_case_ready(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> SourceLink:
        """
        Handle reconstruction-first or source-first arrival.

        The linking service will:
        - resolve an already-existing matching snapshot; or
        - persist waiting_snapshot when the snapshot is missing.
        """
        return await self.source_linking_service.link_reconstructed_flow_case(
            project_id=project_id,
            flow_id=flow_id,
        )

    async def handle_source_snapshot_ready(
        self,
        *,
        project_id: uuid.UUID,
        source_version_key: uuid.UUID,
    ) -> list[SourceLink]:
        """
        Relink reconstructed cases waiting for this exact source version.

        Steps:
        - find SourceLink rows with:
            project_id == project_id
            source_version_key == source_version_key
            status == "waiting_snapshot"
        - call SourceLinkingService once for every waiting case;
        - return the updated SourceLink rows.
        """
        source_links = await self.source_link_repository.list_waiting_by_project_and_source_version_key(
            project_id=project_id, source_version_key=source_version_key
        )
        updated_sources: list[SourceLink] = []
        for link in source_links:
            updated_source_link = (
                await self.source_linking_service.link_reconstructed_flow_case(
                    project_id=project_id,
                    flow_id=link.reconstructed_flow_case.flow_id,
                )
            )
            updated_sources.append(updated_source_link)
        return updated_sources
