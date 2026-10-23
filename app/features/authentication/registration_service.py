import logging
from dataclasses import dataclass
from uuid import UUID

from app.features.authentication.exceptions import (
    ActivationEmailError,
    DuplicateRegistrationError,
    KeycloakDuplicateUserError,
    KeycloakServiceError,
    KeycloakUserLocationError,
    RegistrationDatabaseError,
    RegistrationRecoveryRequiredError,
    UserPersistenceError,
)
from app.features.authentication.schemas import RegistrationRequest
from app.features.authentication.service import KeycloakAdminService
from app.features.authentication.user_service import ThreadlineUserService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RegistrationResult:
    threadline_user_id: UUID
    username: str


class RegistrationService:
    """Coordinate registration across Keycloak and PostgreSQL."""

    def __init__(
        self,
        keycloak: KeycloakAdminService,
        users: ThreadlineUserService,
    ) -> None:
        self.keycloak = keycloak
        self.users = users

    async def register(self, request: RegistrationRequest) -> RegistrationResult:
        access_token = await self.keycloak.get_access_token()
        keycloak_user_was_created = False

        try:
            subject = await self.keycloak.create_user(
                username=request.username,
                email=str(request.email),
                first_name=request.first_name,
                last_name=request.last_name,
                access_token=access_token,
            )
            keycloak_user_was_created = True
        except KeycloakDuplicateUserError:
            subject = await self._resolve_pending_retry(
                request=request,
                access_token=access_token,
            )
        except KeycloakUserLocationError:
            # The POST may have succeeded even when its Location header did not.
            # An exact lookup prevents a retry from creating a second identity.
            subject = await self._resolve_created_user_after_invalid_location(
                request=request,
                access_token=access_token,
            )
            keycloak_user_was_created = True

        try:
            local_user, _ = await self.users.resolve_or_create(subject,request.username)
        except UserPersistenceError as exc:
            if keycloak_user_was_created:
                try:
                    await self.keycloak.delete_user(
                        subject,
                        access_token=access_token,
                    )
                except KeycloakServiceError as compensation_exc:
                    logger.exception(
                        "Registration persistence failed and Keycloak "
                        "compensation also failed",
                        exc_info=compensation_exc,
                    )
                    raise RegistrationRecoveryRequiredError(
                        "Registration was interrupted and must be retried"
                    ) from exc
            raise RegistrationDatabaseError(
                "Registration could not be persisted"
            ) from exc

        try:
            await self.keycloak.send_activation_email(
                subject,
                access_token=access_token,
            )
        except KeycloakServiceError as exc:
            # Keep the pending Keycloak and local records. A retry finds this exact
            # activation-pending identity and attempts email dispatch again.
            raise ActivationEmailError(
                "Account created but activation email dispatch failed"
            ) from exc

        return RegistrationResult(
            threadline_user_id=local_user.id,
            username=local_user.username,
        )

    async def _resolve_pending_retry(
        self,
        *,
        request: RegistrationRequest,
        access_token: str,
    ) -> UUID:
        existing_user = await self.keycloak.find_registration_user(
            username=request.username,
            email=str(request.email),
            access_token=access_token,
        )
        if existing_user is None or not existing_user.activation_pending:
            raise DuplicateRegistrationError("Username or email is already registered")
        return existing_user.id

    async def _resolve_created_user_after_invalid_location(
        self,
        *,
        request: RegistrationRequest,
        access_token: str,
    ) -> UUID:
        existing_user = await self.keycloak.find_registration_user(
            username=request.username,
            email=str(request.email),
            access_token=access_token,
        )
        if existing_user is None or not existing_user.activation_pending:
            raise RegistrationRecoveryRequiredError(
                "Keycloak created an identity that could not be reconciled"
            )
        return existing_user.id
