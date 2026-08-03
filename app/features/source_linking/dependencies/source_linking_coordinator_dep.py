from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.source_intelligence.service import SourceIntelligenceService
from app.features.source_linking.coordinator import SourceLinkingCoordinator
from app.features.source_linking.repository import SourceLinkRepository
from app.features.source_linking.runtime_source_linker import RuntimeSourceLinker
from app.features.source_linking.service import SourceLinkingService


def get_source_linking_coordinator(
    db: AsyncSession = Depends(get_db_session),
) -> SourceLinkingCoordinator:
    source_link_repository = SourceLinkRepository(db)

    source_linking_service = SourceLinkingService(
        reconstructed_flow_case_repository=ReconstructedFlowCaseRepository(db),
        source_intelligence_service=SourceIntelligenceService(db),
        runtime_source_linker=RuntimeSourceLinker(),
        source_link_repository=source_link_repository,
    )

    return SourceLinkingCoordinator(
        db=db,
        source_linking_service=source_linking_service,
        source_link_repository=source_link_repository,
    )


SourceLinkingCoordinatorDep = Annotated[
    SourceLinkingCoordinator,
    Depends(get_source_linking_coordinator),
]
