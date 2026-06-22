from typing import Annotated

from fastapi import APIRouter, Path

from app.common.schemas import ApiResponse
from app.features.runtime_evidence.dependencies.runtime_evidence_service_dep import (
    RuntimeEvidenceServiceDep,
)
from app.features.runtime_evidence.schemas import (
    RuntimeEvidenceFlowSummary,
    RuntimeEvidenceItem,
)

router = APIRouter(prefix="/runtime-evidence", tags=["runtime-events"])


@router.get("/recent", response_model=ApiResponse[list[RuntimeEvidenceFlowSummary]])
async def get_recent_events(
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceFlowSummary]]:
    events = await service.get_recent_flows()
    return ApiResponse(
        data=events,
        message="fetched recent runtime events",
    )


@router.get(
    "/flows/{flow_id}/events",
    response_model=ApiResponse[list[RuntimeEvidenceItem]],
)
async def get_flow_events(
    flow_id: Annotated[str, Path(title="The ID of the item to get")],
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceItem]]:
    events = await service.get_events_by_flow_id(flow_id=flow_id)
    return ApiResponse(data=events)


@router.get(
    "/correlations/{correlation_id}/events",
    response_model=ApiResponse[list[RuntimeEvidenceItem]],
)
async def get_corr_evnets(
    correlation_id: Annotated[str, Path(title="The ID of the item to get")],
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceItem]]:
    events = await service.get_events_by_correlation_id(correlation_id=correlation_id)
    return ApiResponse(data=events)


@router.get(
    "/errors/{flow_id}/events",
    response_model=ApiResponse[list[RuntimeEvidenceItem]],
)
async def get_threadline_events(
    flow_id: Annotated[str, Path(title="The ID of the item to get")],
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceItem]]:
    events = await service.get_error_events_by_flow_id(flow_id=flow_id)
    return ApiResponse(data=events)
