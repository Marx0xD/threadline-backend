from typing import Annotated

from fastapi import APIRouter, Body

from app.common.schemas import ApiResponse
from app.features.ingestion.dependencies.ingestion_service_dep import (
    IngestionServiceDep,
)
from app.features.ingestion.schemas import EventBatchRequest, SidecarAckResponse

router = APIRouter(prefix="/ingest", tags=["Ingestion"])


@router.post("/", response_model=ApiResponse[SidecarAckResponse])
async def ingest_data(
    payload: Annotated[EventBatchRequest, Body()],
    service: IngestionServiceDep,
) -> ApiResponse[SidecarAckResponse]:
    data = await service.ingest_batch(payload=payload)
    print(f"Ingestion result: {data}")
    return ApiResponse(data=data)
