import httpx

from app.features.authentication.config import AuthenticationSettings
from app.features.authentication.exceptions import (
    InvalidKeycloakSessionError,
    KeycloakUnexpectedResponseError,
    KeycloakUnavailableError,
)


class KeycloakOIDCService:
    """Perform end-user OpenID Connect operations against Keycloak."""

    def __init__(
        self,
        settings: AuthenticationSettings,
        client: httpx.AsyncClient,
    ) -> None:
        self._settings = settings
        self._client = client

    async def logout(self, refresh_token: str) -> None:
        """Terminate only the Keycloak session represented by a refresh token."""
        try:
            response = await self._client.post(
                self._settings.logout_url,
                data={
                    "client_id": self._settings.login_client_id,
                    "refresh_token": refresh_token,
                },
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise KeycloakUnavailableError(
                "Keycloak logout endpoint unavailable"
            ) from exc

        if response.status_code == 204:
            return
        if response.status_code in {400, 401}:
            raise InvalidKeycloakSessionError("Keycloak session is invalid or expired")
        raise KeycloakUnexpectedResponseError("Unexpected Keycloak logout response")
