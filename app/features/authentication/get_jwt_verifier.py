from functools import lru_cache

from app.features.authentication.config import get_authentication_settings
from app.features.authentication.jwt_verifier import JWTVerifier


@lru_cache(maxsize=1)
def get_jwt_verifier() -> JWTVerifier:
    settings = get_authentication_settings()
    jwt_verifier = JWTVerifier(settings=settings)

    return jwt_verifier
