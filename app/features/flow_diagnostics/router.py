from __future__ import annotations

from typing import Annotated
from uuid import UUID

from app.features.flow_diagnostics.dependencies.flow_diagnostic_dep import (
    FlowDiagnosticServiceDep,
)
from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    FlowProjectIdDep,
)
from app.common.schemas import ApiResponse
from app.features.flow_diagnostics.schemas import PersistedFlowDiagnosticReport
from app.features.flow_diagnostics.service import (
    FlowDiagnosticPersistenceError,
    FlowDiagnosticServiceError,
    ReconstructedFlowCaseNotFoundError,
)
from fastapi import APIRouter, HTTPException, Query, status

router = APIRouter(
    prefix="/flow-diagnostics",
    tags=["flow-diagnostics"],
)

@router.post(
    "/projects/{project_id}/flows/{flow_id}",
    response_model=ApiResponse[PersistedFlowDiagnosticReport],
    status_code=status.HTTP_200_OK,
)
async def diagnose_flow(
    *,
    project_id: FlowProjectIdDep,
    flow_id: str,
    service: FlowDiagnosticServiceDep,
) -> ApiResponse[PersistedFlowDiagnosticReport]:
    """
    Produce or reuse diagnostics for the current reconstructed flow.

    Responsibilities:
    - accept project_id and flow_id
    - delegate to FlowDiagnosticService.diagnose_flow(...)
    - translate service-layer failures into HTTP responses
    - return PersistedFlowDiagnosticReport
    """
    try:
        report = await service.diagnose_flow(
            project_id=project_id,
            flow_id=flow_id,
        )
        return ApiResponse(data=report, message="Flow diagnostics produced")
    except ReconstructedFlowCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No reconstructed flow found for the given project_id and flow_id",
        ) from exc

    except FlowDiagnosticPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist flow diagnostics",
        ) from exc
    


@router.get(
    "/projects/{project_id}/flows/{flow_id}/latest",
    response_model=ApiResponse[PersistedFlowDiagnosticReport],
    status_code=status.HTTP_200_OK,
)
async def get_latest_diagnostic_report(
    *,
    project_id: FlowProjectIdDep,
    flow_id: str,
    service: FlowDiagnosticServiceDep,
) -> ApiResponse[PersistedFlowDiagnosticReport]:
    """
    Return the most recently persisted diagnostic report for a flow.

    Responsibilities:
    - accept project_id and flow_id
    - delegate to FlowDiagnosticService.get_latest_report(...)
    - return 404 when no persisted report exists
    - return PersistedFlowDiagnosticReport
    """
    try:
        latest_report = await service.get_latest_report(
            project_id=project_id,
            flow_id=flow_id,
        )
    except FlowDiagnosticServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch latest flow diagnostics",
        ) from exc

    if latest_report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No diagnostic report found for the given project_id and flow_id",
        )

    return ApiResponse(
        data=latest_report,
        message="Latest flow diagnostics fetched",
    )


@router.get(
    "/projects/{project_id}/reports/{report_id}",
    response_model=ApiResponse[PersistedFlowDiagnosticReport],
    status_code=status.HTTP_200_OK,
)
async def get_diagnostic_report_by_id(
    *,
    project_id: FlowProjectIdDep,
    report_id: UUID,
    service: FlowDiagnosticServiceDep,
) -> ApiResponse[PersistedFlowDiagnosticReport]:
    try:
        report = await service.get_report_by_id(
            project_id=project_id,
            report_id=report_id,
        )
    except FlowDiagnosticServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch flow diagnostic report",
        ) from exc
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic report not found",
        )
    return ApiResponse(data=report, message="Flow diagnostic report fetched")


@router.get(
    "/projects/{project_id}/flows/{flow_id}/reports",
    response_model=ApiResponse[list[PersistedFlowDiagnosticReport]],
    status_code=status.HTTP_200_OK,
)
async def list_diagnostic_reports_for_flow(
    *,
    project_id: FlowProjectIdDep,
    flow_id: str,
    service: FlowDiagnosticServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApiResponse[list[PersistedFlowDiagnosticReport]]:
    try:
        reports = await service.list_reports_for_flow(
            project_id=project_id,
            flow_id=flow_id,
            limit=limit,
            offset=offset,
        )
    except FlowDiagnosticServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list flow diagnostic reports",
        ) from exc
    return ApiResponse(
        data=reports,
        message=f"{len(reports)} flow diagnostic report(s) fetched",
    )


@router.get(
    "/projects/{project_id}/reports",
    response_model=ApiResponse[list[PersistedFlowDiagnosticReport]],
    status_code=status.HTTP_200_OK,
)
async def list_diagnostic_reports_for_project(
    *,
    project_id: FlowProjectIdDep,
    service: FlowDiagnosticServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApiResponse[list[PersistedFlowDiagnosticReport]]:
    try:
        reports = await service.list_reports_for_project(
            project_id=project_id,
            limit=limit,
            offset=offset,
        )
    except FlowDiagnosticServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list project diagnostic reports",
        ) from exc
    return ApiResponse(
        data=reports,
        message=f"{len(reports)} flow diagnostic report(s) fetched",
    )
