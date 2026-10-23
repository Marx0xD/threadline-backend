from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.features.authentication.dependencies.services import get_registration_service
from app.features.authentication.exceptions import (
    ActivationEmailError,
    DuplicateRegistrationError,
    KeycloakUnavailableError,
    RegistrationDatabaseError,
)
from app.features.authentication.registration_service import RegistrationResult
from app.features.authentication.router import router


@pytest.fixture()
def registration_app():
    application = FastAPI()
    application.include_router(router, prefix="/api/v1")
    yield application
    application.dependency_overrides.clear()


def valid_payload() -> dict[str, str]:
    return {
        "username": "alice",
        "email": "alice@example.com",
        "first_name": "Alice",
        "last_name": "Example",
    }


def post_registration(application, service, payload=None):
    application.dependency_overrides[get_registration_service] = lambda: service
    return TestClient(application).post(
        "/api/v1/auth/register",
        json=payload or valid_payload(),
    )


def test_registration_success_returns_activation_pending(registration_app) -> None:
    user_id = uuid4()
    service = SimpleNamespace(
        register=AsyncMock(
            return_value=RegistrationResult(
                threadline_user_id=user_id,
                username="alice",
            )
        )
    )

    response = post_registration(registration_app, service)

    assert response.status_code == 201
    assert response.json() == {
        "success": True,
        "data": {
            "status": "activation_pending",
            "threadline_user_id": str(user_id),
            "username": "alice",
        },
        "message": "Registration succeeded; account activation is pending",
    }


@pytest.mark.parametrize(
    "payload",
    [
        {**valid_payload(), "username": "x"},
        {**valid_payload(), "username": "invalid name"},
        {**valid_payload(), "email": "not-an-email"},
        {**valid_payload(), "first_name": "   "},
        {**valid_payload(), "password": "must-not-be-accepted"},
    ],
)
def test_registration_invalid_request_returns_422(registration_app, payload) -> None:
    service = SimpleNamespace(register=AsyncMock())

    response = post_registration(registration_app, service, payload)

    assert response.status_code == 422
    service.register.assert_not_awaited()


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (DuplicateRegistrationError("duplicate"), 409),
        (KeycloakUnavailableError("unavailable"), 503),
        (RegistrationDatabaseError("database"), 503),
        (ActivationEmailError("email"), 502),
    ],
)
def test_registration_errors_are_translated(
    registration_app,
    error,
    expected_status,
) -> None:
    service = SimpleNamespace(register=AsyncMock(side_effect=error))

    response = post_registration(registration_app, service)

    assert response.status_code == expected_status
    assert "traceback" not in response.text.lower()
