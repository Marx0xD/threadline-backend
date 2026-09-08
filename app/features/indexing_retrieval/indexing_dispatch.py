import uuid

from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.indexing_retrieval.models import IndexingJob
from app.workers.indexing_worker import process_indexing_job


class IndexingJobDispatcher:
    def __init__(self, job_service: IndexingJobService) -> None:
        self.job_service = job_service

    async def create_and_enqueue(
        self,
        project_id: uuid.UUID,
        artifact_type: ArtifactType,
        artifact_id: uuid.UUID,
        artifact_path: str | None = None,
    ) -> IndexingJob:
        job = await self.job_service.create_job(
            project_id=project_id,
            artifact_type=artifact_type,
            artifact_id=artifact_id,
            artifact_path=artifact_path,
        )

        await process_indexing_job.kiq(str(job.id))

        return job
