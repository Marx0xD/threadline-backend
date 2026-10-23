from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, status

from app.common.schemas import ApiResponse
from app.features.source_linking.dependencies.source_link_query_service_dep import (
    SourceLinkQueryServiceDep,
)
from app.features.source_linking.repository import SourceLinkRepositoryError
from app.features.source_linking.schemas import SourceLinkResponse
from app.features.threadline_project.dependencies.project_ownership_dep import (
    OwnedInternalProjectIdDep,
)

router = APIRouter(
    prefix="/source-linking",
    tags=["Source Linking"],
)


@router.get(
    "/projects/{project_id}/flows/{flow_id}",
    response_model=ApiResponse[SourceLinkResponse],
    status_code=status.HTTP_200_OK,
)
async def get_source_link(
    project_id: OwnedInternalProjectIdDep,
    flow_id: Annotated[str, Path(min_length=1)],
    service: SourceLinkQueryServiceDep,
) -> ApiResponse[SourceLinkResponse]:
    try:
        source_link = await service.get_by_project_and_flow_id(
            project_id=project_id,
            flow_id=flow_id,
        )
    except SourceLinkRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve source link",
        ) from exc

    if source_link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source link not found for this project and flow",
        )

    return ApiResponse(
        data=SourceLinkResponse.model_validate(source_link),
        message="Source link retrieved",
    )
