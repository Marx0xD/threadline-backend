from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.source_linking.query_service import SourceLinkQueryService
from app.features.source_linking.repository import SourceLinkRepository


def get_source_link_query_service(
    db: AsyncSession = Depends(get_db_session),
) -> SourceLinkQueryService:
    return SourceLinkQueryService(
        repository=SourceLinkRepository(db),
    )


SourceLinkQueryServiceDep = Annotated[
    SourceLinkQueryService,
    Depends(get_source_link_query_service),
]
