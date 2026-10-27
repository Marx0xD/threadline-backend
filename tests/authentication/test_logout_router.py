from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.features.authentication.dependencies.services import (
    get_keycloak_oidc_service,
)
from app.features.authentication.exceptions import InvalidKeycloakSessionError
from app.features.authentication.router import router


def test_logout_ends_keycloak_session_and_returns_no_token() -> None:
    application = FastAPI()
    application.include_router(router, prefix="/api/v1")
    service = SimpleNamespace(logout=AsyncMock(return_value=None))
    application.dependency_overrides[get_keycloak_oidc_service] = lambda: service

    response = TestClient(application).post(
        "/api/v1/auth/logout",
        json={"refresh_token": "refresh-token"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == {"logged_out": True}
    assert "refresh-token" not in response.text
    service.logout.assert_awaited_once_with("refresh-token")


def test_logout_invalid_or_expired_session_returns_401() -> None:
    application = FastAPI()
    application.include_router(router, prefix="/api/v1")
    service = SimpleNamespace(
        logout=AsyncMock(side_effect=InvalidKeycloakSessionError("invalid"))
    )
    application.dependency_overrides[get_keycloak_oidc_service] = lambda: service

    response = TestClient(application).post(
        "/api/v1/auth/logout",
        json={"refresh_token": "expired"},
    )

    assert response.status_code == 401
