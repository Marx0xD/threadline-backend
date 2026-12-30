from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.features.authentication.config import AuthenticationSettings
from app.features.authentication.exceptions import (
    InvalidKeycloakSessionError,
    KeycloakDuplicateUserError,
    KeycloakUserLocationError,
)
from app.features.authentication.oidc_service import KeycloakOIDCService
from app.features.authentication.service import KeycloakAdminService


def settings() -> AuthenticationSettings:
    return AuthenticationSettings(
        issuer="http://keycloak:8080/realms/threadline",
        audience="threadline-api",
        jwks_url=(
            "http://keycloak:8080/realms/threadline/protocol/openid-connect/certs"
        ),
        admin_client_id="threadline-backend-admin",
        admin_client_secret=SecretStr("secret"),
    )


@pytest.mark.asyncio
async def test_create_user_uses_required_actions_and_validates_location() -> None:
    subject = uuid4()

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/admin/realms/threadline/users"
        payload = __import__("json").loads(request.content)
        assert payload["requiredActions"] == ["VERIFY_EMAIL", "UPDATE_PASSWORD"]
        assert "password" not in payload
        return httpx.Response(
            201,
            headers={"Location": f"{request.url}/{subject}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = KeycloakAdminService(settings(), client)
        created_subject = await service.create_user(
            username="alice",
            email="alice@example.com",
            first_name="Alice",
            last_name="Example",
            access_token="admin-token",
        )

    assert created_subject == subject


@pytest.mark.asyncio
async def test_create_user_maps_duplicate_and_malformed_location() -> None:
    responses = iter(
        [
            httpx.Response(409),
            httpx.Response(201, headers={"Location": "/users/not-a-uuid"}),
        ]
    )

    async def handler(_: httpx.Request) -> httpx.Response:
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = KeycloakAdminService(settings(), client)
        kwargs = {
            "username": "alice",
            "email": "alice@example.com",
            "first_name": "Alice",
            "last_name": "Example",
            "access_token": "admin-token",
        }
        with pytest.raises(KeycloakDuplicateUserError):
            await service.create_user(**kwargs)
        with pytest.raises(KeycloakUserLocationError):
            await service.create_user(**kwargs)


@pytest.mark.asyncio
async def test_logout_posts_refresh_token_in_body_for_exact_client_session() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.query == b""
        assert request.url.path.endswith("/protocol/openid-connect/logout")
        form = parse_qs(request.content.decode())
        assert form == {
            "client_id": ["threadline-swagger"],
            "refresh_token": ["refresh-token"],
        }
        return httpx.Response(204)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await KeycloakOIDCService(settings(), client).logout("refresh-token")


@pytest.mark.asyncio
async def test_logout_rejects_invalid_or_expired_session() -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(InvalidKeycloakSessionError):
            await KeycloakOIDCService(settings(), client).logout("expired")
