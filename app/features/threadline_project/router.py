from fastapi import APIRouter, HTTPException, status

from app.common.schemas import ApiResponse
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
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[ProjectCreatedResponse]:
    result = await service.create_project(payload)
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
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[list[ProjectResponse]]:
    projects = await service.get_projects()
    return ApiResponse(data=projects)


@router.get("/{project_id}", response_model=ApiResponse[ProjectResponse])
async def get_project(
    project_id: str,
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[ProjectResponse]:
    project = await service.get_project_by_id(project_id)

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )

    return ApiResponse(data=project)


@router.patch("/{project_id}", response_model=ApiResponse[ProjectResponse])
async def update_project(
    project_id: str,
    payload: ProjectCreateRequest,
    service: ThreadlineProjectServiceDep,
) -> ApiResponse[ProjectResponse]:
    project = await service.update_project(
        project_id=project_id,
        name=payload.project_name,
    )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )

    return ApiResponse(data=project, message="Threadline project updated")


@router.post(
    "/{project_id}/ingestion-key/rotate",
    response_model=ApiResponse[RotateIngestionKeyServiceResult],
)
async def rotate_ingestion_key(project_id: str, service: ThreadlineProjectServiceDep):
    key_meta = await service.rotate_ingestion_key(project_id=project_id)
    if key_meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Key Not Found"
        )
    return ApiResponse(data=key_meta, message="key rotated")
