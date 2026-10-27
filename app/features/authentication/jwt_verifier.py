from typing import Any

import jwt
from jwt import PyJWKClient, PyJWTError

from .config import AuthenticationSettings


class InvalidAccessTokenError(Exception):
    pass


class JWTVerifier:
    def __init__(self, settings: AuthenticationSettings):
        self._settings = settings
        self._jwks_client = PyJWKClient(settings.jwks_url)

    def verify(self, token: str) -> dict[str, Any]:
        try:
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)

            return jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                issuer=self._settings.issuer,
                audience=self._settings.audience,
                options={"require": ["exp", "iss", "sub", "aud"]},
            )

        except PyJWTError as exc:
            raise InvalidAccessTokenError("Invalid access token") from exc
