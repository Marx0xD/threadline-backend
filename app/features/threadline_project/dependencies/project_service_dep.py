from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.threadline_project.service import ThreadlineProjectService


def get_threadline_project_service(
    db: AsyncSession = Depends(get_db_session),
) -> ThreadlineProjectService:
    return ThreadlineProjectService(db)


ThreadlineProjectServiceDep = Annotated[
    ThreadlineProjectService,
    Depends(get_threadline_project_service),
]
