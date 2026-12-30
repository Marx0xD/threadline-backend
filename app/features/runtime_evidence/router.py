from typing import Annotated

from fastapi import APIRouter, Path

from app.common.schemas import ApiResponse
from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    FlowProjectIdDep,
)
from app.features.runtime_evidence.dependencies.runtime_evidence_service_dep import (
    RuntimeEvidenceServiceDep,
)
from app.features.runtime_evidence.schemas import (
    RuntimeEvidenceFlowSummary,
    RuntimeEvidenceItem,
)

router = APIRouter(prefix="/runtime-evidence", tags=["runtime-events"])


@router.get(
    "/projects/{project_id}/recent",
    response_model=ApiResponse[list[RuntimeEvidenceFlowSummary]],
)
async def get_recent_events(
    project_id: FlowProjectIdDep,
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceFlowSummary]]:
    events = await service.get_recent_flows_by_project_id(project_id=project_id)
    return ApiResponse(
        data=events,
        message="fetched recent runtime events",
    )


@router.get(
    "/projects/{project_id}/flows/{flow_id}/events",
    response_model=ApiResponse[list[RuntimeEvidenceItem]],
)
async def get_flow_events(
    project_id: FlowProjectIdDep,
    flow_id: Annotated[str, Path(title="The ID of the item to get")],
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceItem]]:
    events = await service.get_events_by_project_and_flow_id(
        project_id=project_id,
        flow_id=flow_id,
    )
    return ApiResponse(data=events)


@router.get(
    "/projects/{project_id}/correlations/{correlation_id}/events",
    response_model=ApiResponse[list[RuntimeEvidenceItem]],
)
async def get_corr_evnets(
    project_id: FlowProjectIdDep,
    correlation_id: Annotated[str, Path(title="The ID of the item to get")],
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceItem]]:
    events = await service.get_events_by_project_and_correlation_id(
        project_id=project_id,
        correlation_id=correlation_id,
    )
    return ApiResponse(data=events)


@router.get(
    "/projects/{project_id}/errors/{flow_id}/events",
    response_model=ApiResponse[list[RuntimeEvidenceItem]],
)
async def get_threadline_events(
    project_id: FlowProjectIdDep,
    flow_id: Annotated[str, Path(title="The ID of the item to get")],
    service: RuntimeEvidenceServiceDep,
) -> ApiResponse[list[RuntimeEvidenceItem]]:
    events = await service.get_error_events_by_project_and_flow_id(
        project_id=project_id,
        flow_id=flow_id,
    )
    return ApiResponse(data=events)
