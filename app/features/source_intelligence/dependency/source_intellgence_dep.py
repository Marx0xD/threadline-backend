from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.source_intelligence.service import SourceIntelligenceService


def get_source_intelligence_service(
    db: AsyncSession = Depends(get_db_session),
) -> SourceIntelligenceService:
    return SourceIntelligenceService(db)


SourceIntelligenceServiceDep = Annotated[
    SourceIntelligenceService,
    Depends(get_source_intelligence_service),
]
