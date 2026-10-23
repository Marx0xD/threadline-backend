from fastapi import APIRouter, HTTPException, status

from app.common.schemas import ApiResponse
from app.features.authentication.dependencies.get_current_threadline_user import (
    CurrentThreadlineUserDep,
)
from app.features.threadline_project.dependencies.project_service_dep import (
    ThreadlineProjectServiceDep,
)
from app.features.threadline_project.schema import (
    ProjectCreatedResponse,
    ProjectCreateRequest,
    ProjectResponse,
    RotateIngestionKeyServiceResult,
)

router = APIRouter(prefix="/threadline-projects", tags=["Threadline Projects"])


@router.post(
    "/",
    response_model=ApiResponse[ProjectCreatedResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_project(
    payload: ProjectCreateRequest,
    current_user: CurrentThreadlineUserDep,
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[ProjectCreatedResponse]:
    result = await service.create_project(payload, owner_id=current_user.id)
    data = ProjectCreatedResponse(
        project=ProjectResponse.model_validate(result.project),
        ingestion_key=result.ingestion_key,
        key_prefix=result.key_prefix,
    )

    return ApiResponse[ProjectCreatedResponse](
        data=data, message="Threadline project created"
    )


@router.get("/", response_model=ApiResponse[list[ProjectResponse]])
async def get_projects(
    current_user: CurrentThreadlineUserDep,
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[list[ProjectResponse]]:
    projects = await service.get_projects(owner_id=current_user.id)
    return ApiResponse(
        data=[ProjectResponse.model_validate(project) for project in projects]
    )


@router.get("/{project_id}", response_model=ApiResponse[ProjectResponse])
async def get_project(
    project_id: str,
    current_user: CurrentThreadlineUserDep,
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[ProjectResponse]:
    project = await service.get_project_by_id(
        project_id,
        owner_id=current_user.id,
    )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )

    return ApiResponse(data=ProjectResponse.model_validate(project))


@router.patch("/{project_id}", response_model=ApiResponse[ProjectResponse])
async def update_project(
    project_id: str,
    payload: ProjectCreateRequest,
    current_user: CurrentThreadlineUserDep,
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[ProjectResponse]:
    project = await service.update_project(
        project_id=project_id,
        name=payload.project_name,
        owner_id=current_user.id,
    )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )

    return ApiResponse(
        data=ProjectResponse.model_validate(project),
        message="Threadline project updated",
    )


@router.post(
    "/{project_id}/ingestion-key/rotate",
    response_model=ApiResponse[RotateIngestionKeyServiceResult],
)
async def rotate_ingestion_key(
    project_id: str,
    current_user: CurrentThreadlineUserDep,
    service: ThreadlineProjectServiceDep,
):
    key_meta = await service.rotate_ingestion_key(
        project_id=project_id,
        owner_id=current_user.id,
    )
    if key_meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Key Not Found"
        )
    return ApiResponse(data=key_meta, message="key rotated")
