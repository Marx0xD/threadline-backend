from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.flow_reconstruction.service import FlowReconstructionService


def get_flow_reconstruction_service(
    db: AsyncSession = Depends(get_db_session),
) -> FlowReconstructionService:
    return FlowReconstructionService(db)


FlowReconstructionServiceDep = Annotated[
    FlowReconstructionService,
    Depends(get_flow_reconstruction_service),
]
