from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
)


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: str = Field(min_length=1)
    username: str
    email: str | None = None
    threadline_user_id: UUID | None = None


class KeycloakTokenResponse(BaseModel):
    access_token: str = Field(min_length=1)
    expires_in: int = Field(gt=0)
    token_type: Literal["Bearer"]
    refresh_expires_in: int | None = None
    scope: str | None = None


class KeycloakUserRepresentation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    username: str
    email: EmailStr | None = None
    email_verified: bool = Field(default=False, alias="emailVerified")
    required_actions: list[str] = Field(default_factory=list, alias="requiredActions")

    @property
    def activation_pending(self) -> bool:
        activation_actions = {"VERIFY_EMAIL", "UPDATE_PASSWORD"}
        return not self.email_verified or bool(
            activation_actions.intersection(self.required_actions)
        )


class RegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=64,
        pattern=r"^[A-Za-z0-9._-]+$",
    )
    email: EmailStr
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)

    @field_validator("username", "first_name", "last_name", mode="before")
    @classmethod
    def strip_nonempty_values(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class RegistrationResponse(BaseModel):
    status: Literal["activation_pending"] = "activation_pending"
    threadline_user_id: UUID
    username: str


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: SecretStr = Field(min_length=1)


class LogoutResponse(BaseModel):
    logged_out: Literal[True] = True
