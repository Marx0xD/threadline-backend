from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.features.authentication.exceptions import (
    ActivationEmailError,
    DuplicateRegistrationError,
    KeycloakDuplicateUserError,
    KeycloakUnexpectedResponseError,
    KeycloakUnavailableError,
    KeycloakUserLocationError,
    RegistrationDatabaseError,
    RegistrationRecoveryRequiredError,
    UserPersistenceError,
)
from app.features.authentication.registration_service import RegistrationService
from app.features.authentication.schemas import (
    KeycloakUserRepresentation,
    RegistrationRequest,
)


def registration_request() -> RegistrationRequest:
    return RegistrationRequest(
        username="alice",
        email="alice@example.com",
        first_name="Alice",
        last_name="Example",
    )


def pending_keycloak_user(subject=None) -> KeycloakUserRepresentation:
    return KeycloakUserRepresentation.model_validate(
        {
            "id": str(subject or uuid4()),
            "username": "alice",
            "email": "alice@example.com",
            "emailVerified": False,
            "requiredActions": ["VERIFY_EMAIL", "UPDATE_PASSWORD"],
        }
    )


def active_keycloak_user() -> KeycloakUserRepresentation:
    return KeycloakUserRepresentation.model_validate(
        {
            "id": str(uuid4()),
            "username": "alice",
            "email": "alice@example.com",
            "emailVerified": True,
            "requiredActions": [],
        }
    )


def services(subject=None):
    keycloak_subject = subject or uuid4()
    local_user = SimpleNamespace(id=uuid4(), username="alice")
    keycloak = SimpleNamespace(
        get_access_token=AsyncMock(return_value="admin-token"),
        create_user=AsyncMock(return_value=keycloak_subject),
        find_registration_user=AsyncMock(return_value=None),
        send_activation_email=AsyncMock(return_value=None),
        delete_user=AsyncMock(return_value=None),
    )
    users = SimpleNamespace(
        resolve_or_create=AsyncMock(return_value=(local_user, True))
    )
    return (
        RegistrationService(keycloak=keycloak, users=users),
        keycloak,
        users,
        local_user,
    )


@pytest.mark.asyncio
async def test_successful_registration_creates_local_user_then_sends_activation() -> (
    None
):
    subject = uuid4()
    service, keycloak, users, local_user = services(subject)

    result = await service.register(registration_request())

    assert result.threadline_user_id == local_user.id
    assert result.username == local_user.username
    users.resolve_or_create.assert_awaited_once_with(subject, "alice")
    keycloak.send_activation_email.assert_awaited_once_with(
        subject,
        access_token="admin-token",
    )
    keycloak.delete_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_active_duplicate_registration_is_rejected() -> None:
    service, keycloak, users, _ = services()
    keycloak.create_user.side_effect = KeycloakDuplicateUserError("duplicate")
    keycloak.find_registration_user.return_value = active_keycloak_user()

    with pytest.raises(DuplicateRegistrationError):
        await service.register(registration_request())

    users.resolve_or_create.assert_not_awaited()
    keycloak.send_activation_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_pending_duplicate_is_a_safe_retry_without_new_identity() -> None:
    pending_user = pending_keycloak_user()
    service, keycloak, users, local_user = services(pending_user.id)
    keycloak.create_user.side_effect = KeycloakDuplicateUserError("duplicate")
    keycloak.find_registration_user.return_value = pending_user

    result = await service.register(registration_request())

    assert result.threadline_user_id == local_user.id
    assert result.username == local_user.username
    users.resolve_or_create.assert_awaited_once_with(pending_user.id, "alice")
    keycloak.send_activation_email.assert_awaited_once_with(
        pending_user.id,
        access_token="admin-token",
    )
    keycloak.delete_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_location_is_reconciled_by_exact_pending_identity() -> None:
    pending_user = pending_keycloak_user()
    service, keycloak, users, _ = services(pending_user.id)
    keycloak.create_user.side_effect = KeycloakUserLocationError("missing")
    keycloak.find_registration_user.return_value = pending_user

    await service.register(registration_request())

    users.resolve_or_create.assert_awaited_once_with(pending_user.id, "alice")


@pytest.mark.asyncio
async def test_database_failure_deletes_new_keycloak_identity() -> None:
    subject = uuid4()
    service, keycloak, users, _ = services(subject)
    users.resolve_or_create.side_effect = UserPersistenceError("database failed")

    with pytest.raises(RegistrationDatabaseError):
        await service.register(registration_request())

    keycloak.delete_user.assert_awaited_once_with(
        subject,
        access_token="admin-token",
    )
    keycloak.send_activation_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_database_compensation_requires_same_request_retry() -> None:
    service, keycloak, users, _ = services()
    users.resolve_or_create.side_effect = UserPersistenceError("database failed")
    keycloak.delete_user.side_effect = KeycloakUnavailableError("unavailable")

    with pytest.raises(RegistrationRecoveryRequiredError):
        await service.register(registration_request())


@pytest.mark.asyncio
async def test_activation_failure_preserves_records_for_safe_retry() -> None:
    service, keycloak, _, _ = services()
    keycloak.send_activation_email.side_effect = KeycloakUnexpectedResponseError(
        "smtp failed"
    )

    with pytest.raises(ActivationEmailError):
        await service.register(registration_request())

    keycloak.delete_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_keycloak_authentication_or_availability_failure_precedes_db_work() -> (
    None
):
    service, keycloak, users, _ = services()
    keycloak.get_access_token.side_effect = KeycloakUnavailableError("unavailable")

    with pytest.raises(KeycloakUnavailableError):
        await service.register(registration_request())

    users.resolve_or_create.assert_not_awaited()
