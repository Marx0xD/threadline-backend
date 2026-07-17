from sqlalchemy.ext.asyncio import AsyncSession

from app.features.threadline_project.models import (
    ThreadlineIngestionKey,
    ThreadlineProject,
)
from app.features.threadline_project.repository import ThreadlineProjectRepository
from app.features.threadline_project.schema import (
    ProjectCreateRequest,
    ProjectCreateServiceResult,
    RotateIngestionKeyServiceResult,
)
from app.features.threadline_project.utils.hash_ingestion_key import (
    generate_hash_ingestion_key,
    generate_raw_ingestion_key,
)


class ThreadlineProjectService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = ThreadlineProjectRepository(db)

    async def create_project(
        self,
        project_data: ProjectCreateRequest,
    ) -> ProjectCreateServiceResult:

        async with self.db.begin():
            project = await self.repository.create_project(project_data)
        
            raw_secret = generate_raw_ingestion_key()
            prefix = raw_secret[:16]
            key_hash = generate_hash_ingestion_key(raw_secret)
            raw_ingestion_key = await self.repository.create_threadline_ingestion_key(
                project_id_fk=project.id,
                project_name=project.project_name,
                prefix=prefix,
                key_hash=key_hash,
                raw_secret=raw_secret,
            )
            return ProjectCreateServiceResult(
                project=project, ingestion_key=raw_ingestion_key, key_prefix=prefix
            )

    async def get_projects(self) -> list[ThreadlineProject]:
        return await self.repository.get_projects()

    async def get_project_by_id(
        self,
        project_id: str,
    ) -> ThreadlineProject | None:
        return await self.repository.get_project_by_id(project_id)

    async def update_project(
        self,
        project_id: str,
        name: str,
    ) -> ThreadlineProject | None:
        async with self.db.begin():
            return await self.repository.update_project(
                project_id=project_id,
                name=name,
            )

    async def rotate_ingestion_key(
        self,
        project_id: str,
    ) -> RotateIngestionKeyServiceResult | None:
        async with self.db.begin():
            project = await self.repository.get_project_by_id(project_id=project_id)
            if project is None:
                return None

            expired_key_meta = await self.repository.revoke_active_ingestion_key(
                project_id_fk=project.id
            )
            if expired_key_meta is None:
                return None
            # current key revoked generating a new one
            raw_secret = generate_raw_ingestion_key()
            prefix = raw_secret[:16]
            key_hash = generate_hash_ingestion_key(raw_secret)

            raw_ingestion_key = await self.repository.create_threadline_ingestion_key(
                project_id_fk=project.id,
                project_name=project.project_name,
                prefix=prefix,
                key_hash=key_hash,
                raw_secret=raw_secret,
            )
            return RotateIngestionKeyServiceResult(
                ingestion_key=raw_ingestion_key,
                key_prefix=prefix,
            )

    async def resolve_ingestion_key(
        self, raw_ingestion_key: str
    ) -> ThreadlineIngestionKey | None:
        if not raw_ingestion_key:
            return None

        prefix = raw_ingestion_key[:16]
        key_hash = generate_hash_ingestion_key(raw_ingestion_key)

        return await self.repository.resolve_ingestion_key_project(
            key_hash=key_hash, prefix=prefix
        )
