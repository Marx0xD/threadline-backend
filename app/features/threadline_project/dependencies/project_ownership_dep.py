import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Path, status

from app.features.authentication.dependencies.get_current_threadline_user import (
    CurrentThreadlineUserDep,
)
from app.features.threadline_project.dependencies.project_service_dep import (
    ThreadlineProjectServiceDep,
)


async def get_owned_internal_project_id(
    project_service: ThreadlineProjectServiceDep,
    current_user: CurrentThreadlineUserDep,
    project_id: Annotated[uuid.UUID, Path()],
) -> uuid.UUID:
    """Resolve an internal project UUID only when the caller owns it."""
    project = await project_service.get_project_by_internal_id(
        project_id=project_id,
        owner_id=current_user.id,
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )
    return project.id


OwnedInternalProjectIdDep = Annotated[
    uuid.UUID,
    Depends(get_owned_internal_project_id),
]
