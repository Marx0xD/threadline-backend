from fastapi import APIRouter, Body, Depends
from sqlalchemy.ext.asyncio import AsyncSession 

from app.database.session import get_db_session
from app.features.ingestion.schemas import EventBatchRequest, SidecarAckResponse
from app.features.ingestion.service import IngestionService

router = APIRouter(prefix="/ingest", tags=["Ingestion"])


@router.post("/")
async def ingest_data(
    payload: EventBatchRequest = Body(...),
    db: AsyncSession = Depends(get_db_session),
) -> SidecarAckResponse:
    data  = await IngestionService.ingest_batch(payload=payload, db=db)
    print(f"Ingestion result: {data}")
    return data
