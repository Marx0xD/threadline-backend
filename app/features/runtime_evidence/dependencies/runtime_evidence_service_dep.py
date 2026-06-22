from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.runtime_evidence.service import RuntimeEvidenceService


def run_time_dep_service(
    db: AsyncSession = Depends(get_db_session),
) -> RuntimeEvidenceService:
    return RuntimeEvidenceService(db)


RuntimeEvidenceServiceDep = Annotated[
    RuntimeEvidenceService,
    Depends(run_time_dep_service),
]
