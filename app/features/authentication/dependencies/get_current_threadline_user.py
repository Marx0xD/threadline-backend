from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.features.authentication.dependencies.get_current_user import get_current_user
from app.features.authentication.dependencies.services import ThreadlineUserServiceDep
from app.features.authentication.exceptions import (
    InvalidKeycloakSubjectError,
    UserPersistenceError,
)
from app.features.authentication.model import ThreadlineUser
from app.features.authentication.schemas import AuthenticatedUser


async def get_current_threadline_user(
    user_service: ThreadlineUserServiceDep,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ThreadlineUser:
    try:
        local_user, _ = await user_service.resolve_or_create(current_user.subject,current_user.username)
        return local_user
    except InvalidKeycloakSubjectError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except UserPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to resolve authenticated user",
        ) from exc


CurrentThreadlineUserDep = Annotated[
    ThreadlineUser,
    Depends(get_current_threadline_user),
]
