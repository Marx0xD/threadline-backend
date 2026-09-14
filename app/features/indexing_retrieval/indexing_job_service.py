
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import utc_now
from app.features.indexing_retrieval.enums import ArtifactType, IndexingJobStatus
from app.features.indexing_retrieval.models import IndexingJob
from app.features.indexing_retrieval.repository import IndexingJobRepository


class IndexingJobService:
    def __init__(self, db: AsyncSession) -> None:
        self.repository = IndexingJobRepository(db)

    async def create_job(
        self,
        project_id: uuid.UUID,
        artifact_type: ArtifactType,
        artifact_id: uuid.UUID,
        artifact_path: str | None = None,
    ) -> IndexingJob:
        job = IndexingJob(
            project_id=project_id,
            artifact_type=artifact_type,
            artifact_id=artifact_id,
            artifact_path=artifact_path,
            status=IndexingJobStatus.PENDING,
            attempts=0,
        )
        return await self.repository.create(job)

    async def get_job(self, job_id: uuid.UUID) -> IndexingJob | None:
        return await self.repository.get_by_id(job_id)

    async def mark_running(self, job: IndexingJob) -> IndexingJob:
        job.status = IndexingJobStatus.RUNNING
        job.attempts += 1
        job.started_at = utc_now()
        job.last_error = None
        return await self.repository.update(job)

    async def mark_completed(self, job: IndexingJob) -> IndexingJob:
        job.status = IndexingJobStatus.COMPLETED
        job.completed_at = utc_now()
        return await self.repository.update(job)

    async def mark_failed(
        self,
        job: IndexingJob,
        error: Exception | str,
    ) -> IndexingJob:
        job.status = IndexingJobStatus.FAILED
        job.last_error = str(error)
        return await self.repository.update(job)
