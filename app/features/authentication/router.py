from fastapi import APIRouter, Depends, HTTPException, status

from app.common.schemas import ApiResponse
from app.features.authentication.dependencies.get_current_user import get_current_user
from app.features.authentication.dependencies.get_current_threadline_user import (
    CurrentThreadlineUserDep,
)
from app.features.authentication.dependencies.services import (
    KeycloakOIDCServiceDep,
    RegistrationServiceDep,
)
from app.features.authentication.exceptions import (
    ActivationEmailError,
    DuplicateRegistrationError,
    InvalidKeycloakSessionError,
    KeycloakAuthenticationError,
    KeycloakUnexpectedResponseError,
    KeycloakUnavailableError,
    RegistrationDatabaseError,
    RegistrationRecoveryRequiredError,
)
from app.features.authentication.schemas import (
    AuthenticatedUser,
    LogoutRequest,
    LogoutResponse,
    RegistrationRequest,
    RegistrationResponse,
)

router = APIRouter(
    prefix="/auth",
    tags=["authentication"],
)


@router.get(
    "/me",
    response_model=ApiResponse[AuthenticatedUser],
    status_code=status.HTTP_200_OK,
)
async def get_authenticated_user(
    local_user: CurrentThreadlineUserDep,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ApiResponse[AuthenticatedUser]:
    return ApiResponse[AuthenticatedUser](
        data=current_user.model_copy(update={"threadline_user_id": local_user.id}),
    )


@router.post(
    "/register",
    response_model=ApiResponse[RegistrationResponse],
    status_code=status.HTTP_201_CREATED,
)
async def register_user(
    payload: RegistrationRequest,
    service: RegistrationServiceDep,
) -> ApiResponse[RegistrationResponse]:
    try:
        result = await service.register(payload)
    except DuplicateRegistrationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already registered",
        ) from exc
    except KeycloakAuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Identity provider authentication failed",
        ) from exc
    except KeycloakUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider is unavailable",
        ) from exc
    except KeycloakUnexpectedResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Identity provider returned an unexpected response",
        ) from exc
    except RegistrationDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration could not be persisted; please retry",
        ) from exc
    except RegistrationRecoveryRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration was interrupted; retry the same registration",
        ) from exc
    except ActivationEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "Account is pending activation but the activation email could "
                "not be sent; retry the same registration"
            ),
        ) from exc

    return ApiResponse(
        data=RegistrationResponse(
            threadline_user_id=result.threadline_user_id,
            username=result.username,
        ),
        message="Registration succeeded; account activation is pending",
    )


@router.post(
    "/logout",
    response_model=ApiResponse[LogoutResponse],
    status_code=status.HTTP_200_OK,
)
async def logout_user(
    payload: LogoutRequest,
    service: KeycloakOIDCServiceDep,
) -> ApiResponse[LogoutResponse]:
    try:
        await service.logout(payload.refresh_token.get_secret_value())
    except InvalidKeycloakSessionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Keycloak session is invalid or expired",
        ) from exc
    except KeycloakUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider is unavailable",
        ) from exc
    except KeycloakUnexpectedResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Identity provider returned an unexpected logout response",
        ) from exc

    return ApiResponse(
        data=LogoutResponse(),
        message="Keycloak session ended; discard all local tokens",
    )
