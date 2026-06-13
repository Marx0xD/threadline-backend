from fastapi import APIRouter,Depends,Path
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.session import get_db_session
from app.features.runtime_evidence.schemas import RuntimeEvidenceFlowSummary, RuntimeEvidenceItem
from app.features.runtime_evidence.service import RunTImeEvidenceQueryService
from app.common.schemas import ApiResponse

from typing import Annotated


router = APIRouter(prefix="/runtime-evidence", tags=["runtime-events"])
runtime_events = RunTImeEvidenceQueryService()

@router.get("/recent",response_model=ApiResponse[list[RuntimeEvidenceFlowSummary]])
async def get_recent_events(db:AsyncSession = Depends(get_db_session)):
    events = await runtime_events.get_recent_flows(db=db)
    return ApiResponse(
        data=events,
        message = "fetched recent runtime events"
    )

@router.get("/flows/{flow_id}/events",response_model=ApiResponse[list[RuntimeEvidenceItem]])
async def get_flow_events(flow_id: Annotated[str, Path(title="The ID of the item to get")],db:AsyncSession = Depends(get_db_session)):
    events = await runtime_events.get_events_by_flow_id(flow_id=flow_id,db=db)
    return ApiResponse(data=events)

@router.get("/correlations/{correlation_id}/events",response_model=ApiResponse[list[RuntimeEvidenceItem]])
async def get_corr_evnets(correlation_id: Annotated[str, Path(title="The ID of the item to get")],db:AsyncSession = Depends(get_db_session)):
    events = await runtime_events.get_events_by_correlation_id(correlation_id=correlation_id,db=db)
    return ApiResponse(
        data=events
    )
@router.get("/errors/{flow_id}/events",response_model=ApiResponse[list[RuntimeEvidenceItem]])
async def get_threadline_events(flow_id: Annotated[str, Path(title="The ID of the item to get")],db:AsyncSession = Depends(get_db_session)):
    events = await runtime_events.get_error_events_by_flow_id(flow_id=flow_id,db=db)
    return ApiResponse(
        data=events
    )
# async def
