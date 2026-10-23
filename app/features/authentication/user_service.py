from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authentication.exceptions import (
    InvalidKeycloakSubjectError,
    UserPersistenceError,
)
from app.features.authentication.model import ThreadlineUser
from app.features.authentication.repository import ThreadlineUserRepository


def normalize_keycloak_subject(subject: UUID | str) -> str:
    try:
        return str(UUID(str(subject)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidKeycloakSubjectError("Keycloak subject must be a UUID") from exc


class ThreadlineUserService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ThreadlineUserRepository(db)

    async def resolve_or_create(
        self,
        subject: UUID | str,
        username: str
    ) -> tuple[ThreadlineUser, bool]:
        normalized_subject = normalize_keycloak_subject(subject)
        try:
            async with self.db.begin():
                return await self.repository.get_or_create_by_keycloak_subject(
                    normalized_subject,
                    username
                )
        except SQLAlchemyError as exc:
            if self.db.in_transaction():
                await self.db.rollback()
            raise UserPersistenceError(
                "Failed to persist the local user identity"
            ) from exc
        except RuntimeError as exc:
            if self.db.in_transaction():
                await self.db.rollback()
            raise UserPersistenceError(
                "Failed to resolve the local user identity"
            ) from exc
