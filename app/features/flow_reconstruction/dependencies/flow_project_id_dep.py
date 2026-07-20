import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Path, status

from app.features.threadline_project.dependencies.project_service_dep import (
    ThreadlineProjectServiceDep,
)


async def get_internal_flow_project_id(
    project_id: Annotated[str, Path(min_length=1)],
    project_service: ThreadlineProjectServiceDep,
) -> uuid.UUID:
    """Resolve the public URL identifier once at the HTTP boundary."""
    project = await project_service.get_project_by_id(project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Threadline project not found",
        )
    return project.id


FlowProjectIdDep = Annotated[uuid.UUID, Depends(get_internal_flow_project_id)]
