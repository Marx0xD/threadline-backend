from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2AuthorizationCodeBearer
from pydantic import ValidationError

from app.features.authentication.config import get_authentication_settings
from app.features.authentication.get_jwt_verifier import get_jwt_verifier
from app.features.authentication.jwt_verifier import (
    InvalidAccessTokenError,
    JWTVerifier,
)
from app.features.authentication.schemas import AuthenticatedUser

authentication_settings = get_authentication_settings()

oauth2_scheme = OAuth2AuthorizationCodeBearer(
    authorizationUrl=authentication_settings.authorization_url,
    tokenUrl=authentication_settings.token_url,
    scopes={"openid": "OpenID Connect"},
    auto_error=False,
)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    verifier: JWTVerifier = Depends(get_jwt_verifier),
) -> AuthenticatedUser:

    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = verifier.verify(token)

        return AuthenticatedUser(
            subject=claims["sub"],
            username=claims.get("preferred_username"),
            email=claims.get("email"),
        )

    except (InvalidAccessTokenError, ValidationError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
