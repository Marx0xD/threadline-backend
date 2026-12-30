import uuid
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import utc_now
from app.features.threadline_project.models import (
    ThreadlineIngestionKey,
    ThreadlineProject,
)
from app.features.threadline_project.schema import ProjectCreateRequest


class ThreadlineProjectRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @staticmethod
    def generate_project_id() -> str:
        return str(uuid.uuid4())

    async def create_project(
        self,
        project_data: ProjectCreateRequest,
        owner_id: UUID,
    ) -> ThreadlineProject:
        try:
            project = ThreadlineProject(
                project_name=project_data.project_name,
                project_id=self.generate_project_id(),
                owner_id=owner_id,
            )

            self.db.add(project)
            await self.db.flush()
            await self.db.refresh(project)

            return project

        except SQLAlchemyError as exc:
            raise RuntimeError("Failed to create threadline project") from exc

    async def get_projects(self, owner_id: UUID) -> list[ThreadlineProject]:
        try:
            query = (
                select(ThreadlineProject)
                .where(ThreadlineProject.owner_id == owner_id)
                .order_by(ThreadlineProject.created_at.asc())
            )

            result = await self.db.execute(query)

            return list(result.scalars().all())

        except SQLAlchemyError as exc:
            raise RuntimeError("Failed to fetch threadline projects") from exc

    async def get_project_by_id(
        self,
        project_id: str,
        owner_id: UUID,
    ) -> ThreadlineProject | None:
        try:
            query = (
                select(ThreadlineProject)
                .where(ThreadlineProject.project_id == project_id)
                .where(ThreadlineProject.owner_id == owner_id)
                .order_by(ThreadlineProject.created_at.asc())
            )

            result = await self.db.execute(query)

            return result.scalars().first()

        except SQLAlchemyError as exc:
            raise RuntimeError("Failed to fetch threadline projects") from exc

    async def get_project_by_internal_id(
        self,
        project_id: UUID,
        owner_id: UUID,
    ) -> ThreadlineProject | None:
        try:
            result = await self.db.execute(
                select(ThreadlineProject)
                .where(ThreadlineProject.id == project_id)
                .where(ThreadlineProject.owner_id == owner_id)
            )
            return result.scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise RuntimeError("Failed to fetch threadline project") from exc

    async def update_project(
        self,
        project_id: str,
        name: str,
        owner_id: UUID,
    ) -> ThreadlineProject | None:
        stmt = (
            select(ThreadlineProject)
            .where(ThreadlineProject.project_id == project_id)
            .where(ThreadlineProject.owner_id == owner_id)
        )

        result = await self.db.execute(stmt)
        project = result.scalar_one_or_none()

        if project is None:
            return None

        project.project_name = name

        await self.db.flush()
        await self.db.refresh(project)

        return project

    async def create_threadline_ingestion_key(
        self,
        project_id_fk: UUID,
        project_name: str,
        raw_secret: str,
        prefix: str,
        key_hash: str,
    ) -> str:
        ingestion_key_meta = ThreadlineIngestionKey(
            project_id_fk=project_id_fk,
            key_name=f"{project_name}-default-key",
            key_prefix=prefix,
            key_hash=key_hash,
        )
        self.db.add(ingestion_key_meta)
        await self.db.flush()
        return raw_secret

    async def revoke_active_ingestion_key(
        self,
        project_id_fk: UUID,
    ) -> ThreadlineIngestionKey | None:
        query = (
            select(ThreadlineIngestionKey)
            .where(ThreadlineIngestionKey.project_id_fk == project_id_fk)
            .where(ThreadlineIngestionKey.revoked_at.is_(None))
        )
        result = await self.db.execute(query)
        ingestion_key_meta = result.scalar_one_or_none()
        if ingestion_key_meta is None:
            return None
        ingestion_key_meta.revoked_at = utc_now()
        await self.db.flush()
        await self.db.refresh(ingestion_key_meta)
        return ingestion_key_meta

    async def resolve_ingestion_key_project(
        self, key_hash: str, prefix: str
    ) -> ThreadlineIngestionKey | None:
        query = (
            select(ThreadlineIngestionKey)
            .where(ThreadlineIngestionKey.key_prefix == prefix)
            .where(ThreadlineIngestionKey.key_hash == key_hash)
            .where(ThreadlineIngestionKey.revoked_at.is_(None))
        )
        result = await self.db.execute(query)
        ingestion_key_meta = result.scalar_one_or_none()
        if ingestion_key_meta is None:
            return None
        return ingestion_key_meta
