from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authentication.model import ThreadlineUser


class ThreadlineUserRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_keycloak_subject(
        self,
        keycloak_subject: str,
    ) -> ThreadlineUser | None:
        result = await self.db.execute(
            select(ThreadlineUser).where(
                ThreadlineUser.keycloak_subject == keycloak_subject
            )
        )
        return result.scalar_one_or_none()

    async def get_or_create_by_keycloak_subject(
        self,
        keycloak_subject: str,
        username:str
    ) -> tuple[ThreadlineUser, bool]:
        """Atomically create one local row for a Keycloak subject."""
        statement = (
            insert(ThreadlineUser)
            .values(keycloak_subject=keycloak_subject,username=username)
            .on_conflict_do_nothing(index_elements=[ThreadlineUser.keycloak_subject])
            .returning(ThreadlineUser)
        )
        result = await self.db.execute(statement)
        created_user = result.scalar_one_or_none()
        if created_user is not None:
            return created_user, True

        existing_user = await self.get_by_keycloak_subject(keycloak_subject)
        if existing_user is None:
            raise RuntimeError(
                "Keycloak subject conflict did not resolve to a local user"
            )
        return existing_user, False
