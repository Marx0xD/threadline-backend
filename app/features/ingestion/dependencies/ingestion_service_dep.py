from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.indexing_retrieval.indexing_dispatch import (
    IndexingJobDispatcher,
)
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.ingestion.service import IngestionService


def get_ingestion_service(
    db: AsyncSession = Depends(get_db_session),
) -> IngestionService:
    indexing_job_service = IndexingJobService(db)
    indexing_job_dispatcher = IndexingJobDispatcher(indexing_job_service)
    return IngestionService(db, indexing_job_dispatcher)


IngestionServiceDep = Annotated[
    IngestionService,
    Depends(get_ingestion_service),
]
