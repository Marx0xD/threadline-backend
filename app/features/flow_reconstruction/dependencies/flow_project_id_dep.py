import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Path, status

from app.features.authentication.dependencies.get_current_threadline_user import (
    CurrentThreadlineUserDep,
)
from app.features.threadline_project.dependencies.project_service_dep import (
    ThreadlineProjectServiceDep,
)


async def get_internal_flow_project_id(
    project_service: ThreadlineProjectServiceDep,
    current_user: CurrentThreadlineUserDep,
    project_id: Annotated[str, Path(min_length=1)],
) -> uuid.UUID:
    """Resolve an owned public project identifier at the HTTP boundary."""
    project = await project_service.get_project_by_id(
        project_id,
        owner_id=current_user.id,
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )
    return project.id


FlowProjectIdDep = Annotated[uuid.UUID, Depends(get_internal_flow_project_id)]
