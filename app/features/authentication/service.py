from __future__ import annotations

from json import JSONDecodeError
from uuid import UUID

import httpx
from pydantic import TypeAdapter, ValidationError

from app.features.authentication.config import AuthenticationSettings
from app.features.authentication.exceptions import (
    KeycloakAuthenticationError,
    KeycloakDuplicateUserError,
    KeycloakUnexpectedResponseError,
    KeycloakUnavailableError,
    KeycloakUserLocationError,
)
from app.features.authentication.schemas import (
    KeycloakTokenResponse,
    KeycloakUserRepresentation,
)

keycloak_users_adapter = TypeAdapter(list[KeycloakUserRepresentation])


class KeycloakAdminService:
    """Perform only administrative HTTP operations against Keycloak."""

    def __init__(
        self,
        settings: AuthenticationSettings,
        client: httpx.AsyncClient,
    ) -> None:
        self._settings = settings
        self._client = client

    async def get_access_token(self) -> str:
        """Obtain an administrative token using Client Credentials."""
        try:
            response = await self._client.post(
                url=self._settings.token_url,
                data={"grant_type": "client_credentials"},
                auth=(
                    self._settings.admin_client_id,
                    self._settings.admin_client_secret.get_secret_value(),
                ),
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise KeycloakUnavailableError(
                "Keycloak token endpoint unavailable"
            ) from exc

        if response.status_code in {400, 401, 403}:
            raise KeycloakAuthenticationError(
                "Keycloak rejected the administrative client"
            )
        if response.status_code != 200:
            raise KeycloakUnexpectedResponseError("Unexpected Keycloak token response")

        try:
            token_response = KeycloakTokenResponse.model_validate(response.json())
        except (JSONDecodeError, ValidationError, ValueError) as exc:
            raise KeycloakUnexpectedResponseError(
                "Invalid Keycloak token response"
            ) from exc
        return token_response.access_token

    async def create_user(
        self,
        *,
        username: str,
        email: str,
        first_name: str,
        last_name: str,
        access_token: str | None = None,
    ) -> UUID:
        """Create a Keycloak user and return its validated subject UUID."""
        token = access_token or await self.get_access_token()
        try:
            response = await self._client.post(
                url=f"{self._settings.admin_realm_url}/users",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "username": username,
                    "email": email,
                    "firstName": first_name,
                    "lastName": last_name,
                    "enabled": True,
                    "emailVerified": False,
                    "requiredActions": ["VERIFY_EMAIL", "UPDATE_PASSWORD"],
                },
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise KeycloakUnavailableError(
                "Keycloak user endpoint unavailable"
            ) from exc

        if response.status_code == 409:
            raise KeycloakDuplicateUserError(
                "Keycloak username or email already exists"
            )
        if response.status_code in {401, 403}:
            raise KeycloakAuthenticationError(
                "Keycloak rejected the administrative token"
            )
        if response.status_code != 201:
            raise KeycloakUnexpectedResponseError(
                "Unexpected Keycloak user creation response"
            )

        location = response.headers.get("location")
        if not location:
            raise KeycloakUserLocationError(
                "Keycloak create response omitted the Location header"
            )
        try:
            return UUID(location.rstrip("/").rsplit("/", 1)[-1])
        except (AttributeError, ValueError) as exc:
            raise KeycloakUserLocationError(
                "Keycloak create response contained a malformed Location header"
            ) from exc

    async def find_registration_user(
        self,
        *,
        username: str,
        email: str,
        access_token: str | None = None,
    ) -> KeycloakUserRepresentation | None:
        """Find only an exact username-and-email match for retry recovery."""
        token = access_token or await self.get_access_token()
        try:
            response = await self._client.get(
                url=f"{self._settings.admin_realm_url}/users",
                headers={"Authorization": f"Bearer {token}"},
                params={"username": username, "exact": "true"},
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise KeycloakUnavailableError(
                "Keycloak user endpoint unavailable"
            ) from exc

        if response.status_code in {401, 403}:
            raise KeycloakAuthenticationError(
                "Keycloak rejected the administrative token"
            )
        if response.status_code != 200:
            raise KeycloakUnexpectedResponseError(
                "Unexpected Keycloak user lookup response"
            )

        try:
            users = keycloak_users_adapter.validate_python(response.json())
        except (JSONDecodeError, ValidationError, ValueError) as exc:
            raise KeycloakUnexpectedResponseError(
                "Invalid Keycloak user lookup response"
            ) from exc

        normalized_username = username.casefold()
        normalized_email = email.casefold()
        matches = [
            user
            for user in users
            if user.username.casefold() == normalized_username
            and user.email is not None
            and str(user.email).casefold() == normalized_email
        ]
        if len(matches) > 1:
            raise KeycloakUnexpectedResponseError(
                "Keycloak returned multiple exact registration identities"
            )
        return matches[0] if matches else None

    async def send_activation_email(
        self,
        user_id: UUID | str,
        *,
        access_token: str | None = None,
    ) -> None:
        """Request email verification and initial password setup."""
        token = access_token or await self.get_access_token()
        try:
            response = await self._client.put(
                url=(
                    f"{self._settings.admin_realm_url}/users/{user_id}"
                    "/execute-actions-email"
                ),
                headers={"Authorization": f"Bearer {token}"},
                json=["VERIFY_EMAIL", "UPDATE_PASSWORD"],
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise KeycloakUnavailableError(
                "Keycloak activation endpoint unavailable"
            ) from exc

        if response.status_code in {401, 403}:
            raise KeycloakAuthenticationError(
                "Keycloak rejected the administrative token"
            )
        if response.status_code != 204:
            raise KeycloakUnexpectedResponseError(
                "Unexpected Keycloak activation response"
            )

    async def delete_user(
        self,
        user_id: UUID | str,
        *,
        access_token: str | None = None,
    ) -> None:
        """Delete a newly-created identity as registration compensation."""
        token = access_token or await self.get_access_token()
        try:
            response = await self._client.delete(
                url=f"{self._settings.admin_realm_url}/users/{user_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise KeycloakUnavailableError(
                "Keycloak user endpoint unavailable"
            ) from exc

        if response.status_code in {204, 404}:
            return
        if response.status_code in {401, 403}:
            raise KeycloakAuthenticationError(
                "Keycloak rejected the administrative token"
            )
        raise KeycloakUnexpectedResponseError(
            "Unexpected Keycloak user deletion response"
        )
