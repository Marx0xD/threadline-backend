from typing import Annotated

from fastapi import APIRouter, Body, Path, Query, status
from fastapi.responses import JSONResponse

from app.common.schemas import ApiErrorResponse, ApiResponse
from app.features.flow_reconstruction.dependencies.flow_reconstruction_service_dep import (
    FlowReconstructionServiceDep,
)
from app.features.flow_reconstruction.dependencies.flow_reconstructor_dep import (
    FlowReconstructorDep,
)
from app.features.flow_reconstruction.reconstructor import FlowEvidenceNotFoundError
from app.features.flow_reconstruction.schemas import ReconstructedFlowCaseResponse

router = APIRouter(prefix="/flow-reconstruction", tags=["Flow Reconstruction"])


@router.post(
    "/reconstruct/projects/{project_id}/flows/{flow_id}",
    response_model=ApiResponse[ReconstructedFlowCaseResponse],
    status_code=status.HTTP_200_OK,
)
async def reconstruct_flow(
    project_id: Annotated[str, Path(min_length=1)],
    flow_id: Annotated[str, Path(min_length=1)],
    reconstructor: FlowReconstructorDep,
) -> ApiResponse[ReconstructedFlowCaseResponse] | JSONResponse:
    try:
        case = await reconstructor.reconstruct_flow(
            project_id=project_id,
            flow_id=flow_id,
        )
    except FlowEvidenceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ApiErrorResponse(
                message="No runtime events found for this flow.",
            ).model_dump(mode="json"),
        )

    return ApiResponse(
        data=ReconstructedFlowCaseResponse.model_validate(case),
        message="Flow reconstructed successfully.",
    )


@router.post(
    "/reconstruct/projects/{project_id}/flows",
    response_model=ApiResponse[list[ReconstructedFlowCaseResponse]],
    status_code=status.HTTP_200_OK,
)
async def reconstruct_many_flows(
    project_id: Annotated[str, Path(min_length=1)],
    flow_ids: Annotated[list[str], Body(embed=True)],
    reconstructor: FlowReconstructorDep,
) -> ApiResponse[list[ReconstructedFlowCaseResponse]] | JSONResponse:
    if not flow_ids:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ApiErrorResponse(
                message="flow_ids must contain at least one flow id.",
            ).model_dump(mode="json"),
        )

    try:
        cases = await reconstructor.reconstruct_many_flows(
            project_id=project_id,
            flow_ids=flow_ids,
        )
    except FlowEvidenceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ApiErrorResponse(
                message="No runtime events found for this flow.",
            ).model_dump(mode="json"),
        )

    response_cases = [
        ReconstructedFlowCaseResponse.model_validate(case) for case in cases
    ]
    return ApiResponse(
        data=response_cases,
        message=f"{len(response_cases)} flow(s) reconstructed successfully.",
    )


@router.post(
    "/reconstruct/projects/{project_id}/flows/{flow_id}/cached",
    response_model=ApiResponse[ReconstructedFlowCaseResponse],
    status_code=status.HTTP_200_OK,
)
async def get_or_reconstruct_flow(
    project_id: Annotated[str, Path(min_length=1)],
    flow_id: Annotated[str, Path(min_length=1)],
    reconstructor: FlowReconstructorDep,
) -> ApiResponse[ReconstructedFlowCaseResponse] | JSONResponse:
    try:
        case = await reconstructor.get_or_reconstruct_flow(
            project_id=project_id,
            flow_id=flow_id,
        )
    except FlowEvidenceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ApiErrorResponse(
                message="No runtime events found for this flow.",
            ).model_dump(mode="json"),
        )

    return ApiResponse(
        data=ReconstructedFlowCaseResponse.model_validate(case),
        message="Flow case fetched successfully.",
    )


@router.post(
    "/reconstruct/projects/{project_id}/flows/cache",
    response_model=ApiResponse[list[ReconstructedFlowCaseResponse]],
    status_code=status.HTTP_200_OK,
)
async def get_or_reconstruct_many_flows(
    project_id: Annotated[str, Path(min_length=1)],
    flow_ids: Annotated[list[str], Body(embed=True)],
    reconstructor: FlowReconstructorDep,
) -> ApiResponse[list[ReconstructedFlowCaseResponse]] | JSONResponse:
    if not flow_ids:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ApiErrorResponse(
                message="flow_ids must contain at least one flow id.",
            ).model_dump(mode="json"),
        )

    try:
        cases = await reconstructor.get_or_reconstruct_many_flows(
            project_id=project_id,
            flow_ids=flow_ids,
        )
    except FlowEvidenceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ApiErrorResponse(
                message="No runtime events found for this flow.",
            ).model_dump(mode="json"),
        )

    response_cases = [
        ReconstructedFlowCaseResponse.model_validate(case) for case in cases
    ]
    return ApiResponse(
        data=response_cases,
        message=f"{len(response_cases)} flow case(s) fetched.",
    )


@router.get(
    "/cases/projects/{project_id}/flows/{flow_id}",
    response_model=ApiResponse[ReconstructedFlowCaseResponse],
    status_code=status.HTTP_200_OK,
)
async def get_case_by_project_and_flow(
    project_id: Annotated[str, Path(min_length=1)],
    flow_id: Annotated[str, Path(min_length=1)],
    service: FlowReconstructionServiceDep,
) -> ApiResponse[ReconstructedFlowCaseResponse] | JSONResponse:
    case = await service.get_case_by_project_and_flow(
        project_id=project_id,
        flow_id=flow_id,
    )
    if case is None:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ApiErrorResponse(
                message="No reconstructed case found for this project and flow.",
            ).model_dump(mode="json"),
        )

    return ApiResponse(
        data=ReconstructedFlowCaseResponse.model_validate(case),
        message="Flow case fetched successfully.",
    )


@router.post(
    "/cases/projects/{project_id}/flows/batch",
    response_model=ApiResponse[list[ReconstructedFlowCaseResponse]],
    status_code=status.HTTP_200_OK,
)
async def get_cases_by_project_and_flow_ids(
    project_id: Annotated[str, Path(min_length=1)],
    flow_ids: Annotated[list[str], Body(embed=True)],
    service: FlowReconstructionServiceDep,
) -> ApiResponse[list[ReconstructedFlowCaseResponse]] | JSONResponse:
    if not flow_ids:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ApiErrorResponse(
                message="flow_ids must contain at least one flow id.",
            ).model_dump(mode="json"),
        )

    cases = await service.get_cases_by_project_and_flow_ids(
        project_id=project_id,
        flow_ids=flow_ids,
    )
    response_cases = [
        ReconstructedFlowCaseResponse.model_validate(case) for case in cases
    ]
    return ApiResponse(
        data=response_cases,
        message=f"{len(response_cases)} flow case(s) fetched.",
    )


@router.get(
    "/cases/projects/{project_id}",
    response_model=ApiResponse[list[ReconstructedFlowCaseResponse]],
    status_code=status.HTTP_200_OK,
)
async def list_cases_by_project_id(
    project_id: Annotated[str, Path(min_length=1)],
    service: FlowReconstructionServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApiResponse[list[ReconstructedFlowCaseResponse]]:
    cases = await service.list_cases_by_project_id(
        project_id=project_id,
        limit=limit,
        offset=offset,
    )
    response_cases = [
        ReconstructedFlowCaseResponse.model_validate(case) for case in cases
    ]
    return ApiResponse(
        data=response_cases,
        message=f"{len(response_cases)} flow case(s) fetched.",
    )


@router.get(
    "/cases/flows/{flow_id}",
    response_model=ApiResponse[ReconstructedFlowCaseResponse],
    status_code=status.HTTP_200_OK,
)
async def get_case_by_flow_id(
    flow_id: Annotated[str, Path(min_length=1)],
    service: FlowReconstructionServiceDep,
) -> ApiResponse[ReconstructedFlowCaseResponse] | JSONResponse:
    case = await service.get_case_by_flow_id(flow_id=flow_id)
    if case is None:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ApiErrorResponse(
                message="No reconstructed case found for this flow.",
            ).model_dump(mode="json"),
        )

    return ApiResponse(
        data=ReconstructedFlowCaseResponse.model_validate(case),
        message="Flow case fetched successfully.",
    )
