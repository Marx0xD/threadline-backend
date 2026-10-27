from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthenticationSettings(BaseSettings):
    issuer: str
    audience: str
    jwks_url: str
    admin_client_id: str
    admin_client_secret: SecretStr
    login_client_id: str = "threadline-swagger"
    http_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    @field_validator("issuer", "jwks_url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def authorization_url(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/auth"

    @property
    def token_url(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/token"

    @property
    def logout_url(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/logout"

    @property
    def admin_realm_url(self) -> str:
        marker = "/realms/"
        if marker not in self.issuer:
            raise ValueError("Keycloak issuer must identify a realm")
        base_url, realm_name = self.issuer.split(marker, 1)
        if not base_url or not realm_name or "/" in realm_name:
            raise ValueError("Keycloak issuer must identify exactly one realm")
        return f"{base_url}/admin/realms/{realm_name}"

    model_config = SettingsConfigDict(
        env_prefix="KEYCLOAK_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )


@lru_cache
def get_authentication_settings() -> AuthenticationSettings:
    return AuthenticationSettings()
