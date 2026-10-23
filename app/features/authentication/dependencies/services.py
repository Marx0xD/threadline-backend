from collections.abc import AsyncGenerator
from typing import Annotated

import httpx
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.authentication.config import (
    AuthenticationSettings,
    get_authentication_settings,
)
from app.features.authentication.oidc_service import KeycloakOIDCService
from app.features.authentication.registration_service import RegistrationService
from app.features.authentication.service import KeycloakAdminService
from app.features.authentication.user_service import ThreadlineUserService


async def get_keycloak_http_client(
    settings: AuthenticationSettings = Depends(get_authentication_settings),
) -> AsyncGenerator[httpx.AsyncClient, None]:
    async with httpx.AsyncClient(
        timeout=settings.http_timeout_seconds,
        follow_redirects=False,
    ) as client:
        yield client


def get_keycloak_admin_service(
    settings: AuthenticationSettings = Depends(get_authentication_settings),
    client: httpx.AsyncClient = Depends(get_keycloak_http_client),
) -> KeycloakAdminService:
    return KeycloakAdminService(settings=settings, client=client)


def get_keycloak_oidc_service(
    settings: AuthenticationSettings = Depends(get_authentication_settings),
    client: httpx.AsyncClient = Depends(get_keycloak_http_client),
) -> KeycloakOIDCService:
    return KeycloakOIDCService(settings=settings, client=client)


def get_threadline_user_service(
    db: AsyncSession = Depends(get_db_session),
) -> ThreadlineUserService:
    return ThreadlineUserService(db)


def get_registration_service(
    keycloak: KeycloakAdminService = Depends(get_keycloak_admin_service),
    users: ThreadlineUserService = Depends(get_threadline_user_service),
) -> RegistrationService:
    return RegistrationService(keycloak=keycloak, users=users)


RegistrationServiceDep = Annotated[
    RegistrationService,
    Depends(get_registration_service),
]
KeycloakOIDCServiceDep = Annotated[
    KeycloakOIDCService,
    Depends(get_keycloak_oidc_service),
]
ThreadlineUserServiceDep = Annotated[
    ThreadlineUserService,
    Depends(get_threadline_user_service),
]
