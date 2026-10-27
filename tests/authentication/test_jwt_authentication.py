from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.features.authentication.config import AuthenticationSettings
from app.features.authentication.dependencies.get_current_user import (
    get_current_user,
    oauth2_scheme,
)
from app.features.authentication.dependencies.services import (
    get_threadline_user_service,
)
from app.features.authentication.get_jwt_verifier import get_jwt_verifier
from app.features.authentication.jwt_verifier import (
    InvalidAccessTokenError,
    JWTVerifier,
)
from app.main import app

ISSUER = "http://localhost:8080/realms/threadline"
AUDIENCE = "threadline-api"


@pytest.fixture(scope="module")
def signing_keys():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    return private_key, other_private_key


def settings() -> AuthenticationSettings:
    return AuthenticationSettings(
        issuer=ISSUER,
        audience=AUDIENCE,
        jwks_url=f"{ISSUER}/protocol/openid-connect/certs",
        admin_client_id="admin-client",
        admin_client_secret=SecretStr("admin-secret"),
    )


def claims(**overrides):
    now = datetime.now(UTC)
    values = {
        "sub": str(uuid4()),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "exp": now + timedelta(minutes=5),
        "iat": now,
        "preferred_username": "alice",
        "email": "alice@example.com",
    }
    values.update(overrides)
    return values


def verifier_for(public_key) -> JWTVerifier:
    verifier = JWTVerifier(settings())
    verifier._jwks_client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=public_key)
    )
    return verifier


def encoded_token(private_key, **overrides) -> str:
    return jwt.encode(claims(**overrides), private_key, algorithm="RS256")


def test_successful_jwt_authentication(signing_keys) -> None:
    private_key, _ = signing_keys
    verifier = verifier_for(private_key.public_key())

    authenticated = get_current_user(encoded_token(private_key), verifier)

    assert authenticated.username == "alice"
    assert authenticated.email == "alice@example.com"
    assert authenticated.threadline_user_id is None


def test_missing_access_token_returns_401(signing_keys) -> None:
    private_key, _ = signing_keys

    with pytest.raises(HTTPException) as raised:
        get_current_user(None, verifier_for(private_key.public_key()))

    assert raised.value.status_code == 401


@pytest.mark.parametrize(
    "claim_overrides",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
        {"iss": "https://issuer.invalid/realms/threadline"},
        {"aud": "another-api"},
    ],
)
def test_expired_issuer_and_audience_tokens_are_rejected(
    signing_keys,
    claim_overrides,
) -> None:
    private_key, _ = signing_keys
    verifier = verifier_for(private_key.public_key())

    with pytest.raises(InvalidAccessTokenError):
        verifier.verify(encoded_token(private_key, **claim_overrides))


def test_invalid_signature_is_rejected(signing_keys) -> None:
    private_key, other_private_key = signing_keys
    verifier = verifier_for(other_private_key.public_key())

    with pytest.raises(InvalidAccessTokenError):
        verifier.verify(encoded_token(private_key))


def test_authenticated_me_accepts_verified_jwt_and_resolves_local_identity(
    signing_keys,
) -> None:
    private_key, _ = signing_keys
    subject = uuid4()
    local_user = SimpleNamespace(id=uuid4())
    verifier = verifier_for(private_key.public_key())
    user_service = SimpleNamespace(
        resolve_or_create=AsyncMock(return_value=(local_user, False))
    )
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_threadline_user_service] = lambda: user_service
    try:
        response = TestClient(app).get(
            "/api/v1/auth/me",
            headers={
                "Authorization": (
                    "Bearer " + encoded_token(private_key, sub=str(subject))
                )
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["data"] == {
        "subject": str(subject),
        "username": "alice",
        "email": "alice@example.com",
        "threadline_user_id": str(local_user.id),
    }
    user_service.resolve_or_create.assert_awaited_once_with(str(subject))


def test_authenticated_me_rejects_invalid_and_expired_jwts(signing_keys) -> None:
    private_key, other_private_key = signing_keys
    verifier = verifier_for(private_key.public_key())
    user_service = SimpleNamespace(resolve_or_create=AsyncMock())
    rejected_tokens = [
        "not-a-jwt",
        encoded_token(
            private_key,
            exp=datetime.now(UTC) - timedelta(seconds=1),
        ),
        encoded_token(other_private_key),
    ]

    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_threadline_user_service] = lambda: user_service
    try:
        responses = [
            TestClient(app).get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            for token in rejected_tokens
        ]
    finally:
        app.dependency_overrides.clear()

    assert [response.status_code for response in responses] == [401, 401, 401]
    user_service.resolve_or_create.assert_not_awaited()


def test_oauth2_scheme_and_swagger_keep_authorization_code_pkce() -> None:
    authorization_code = oauth2_scheme.model.flows.authorizationCode

    assert authorization_code is not None
    assert authorization_code.authorizationUrl.endswith(
        "/realms/threadline/protocol/openid-connect/auth"
    )
    assert authorization_code.tokenUrl.endswith(
        "/realms/threadline/protocol/openid-connect/token"
    )
    assert app.swagger_ui_init_oauth == {
        "clientId": "threadline-swagger",
        "scopes": "openid",
        "usePkceWithAuthorizationCodeGrant": True,
    }
