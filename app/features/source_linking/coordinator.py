import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import SourceLinkRepository
from app.features.source_linking.service import SourceLinkingService


class SourceLinkingCoordinator:
    def __init__(
        self,
        *,
        db: AsyncSession,
        source_linking_service: SourceLinkingService,
        source_link_repository: SourceLinkRepository,
    ) -> None:
        self.db = db
        self.source_linking_service = source_linking_service
        self.source_link_repository = source_link_repository

    async def handle_reconstructed_case_ready(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> SourceLink:
        try:
            source_link = (
                await self.source_linking_service.link_reconstructed_flow_case(
                    project_id=project_id,
                    flow_id=flow_id,
                )
            )

            await self.db.commit()

            return source_link

        except Exception:
            await self.db.rollback()
            raise

    async def handle_source_snapshot_ready(
        self,
        *,
        project_id: uuid.UUID,
        source_version_key: uuid.UUID,
    ) -> list[SourceLink]:
        try:
            source_links = await self.source_link_repository.list_waiting_by_project_and_source_version_key(
                project_id=project_id,
                source_version_key=source_version_key,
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

            await self.db.commit()

            return updated_sources

        except Exception:
            await self.db.rollback()
            raise
