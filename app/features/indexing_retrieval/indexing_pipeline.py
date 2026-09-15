import uuid

from app.features.indexing_retrieval.artifact_loader import ArtifactLoader
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.indexing_retrieval.indexing_service import (
    IndexingService,
)


class IndexingPipeline:
    def __init__(
        self,
        job_service: IndexingJobService,
        artifact_loader: ArtifactLoader,
        indexing_service: IndexingService,
    ) -> None:
        self.job_service = job_service
        self.artifact_loader = artifact_loader
        self.indexing_service = indexing_service

    async def process_job(
        self,
        job_id: uuid.UUID,
    ) -> None:
        job = await self.job_service.get_job(job_id)

        if job is None:
            raise ValueError(
                f"Indexing job not found for job_id={job_id}"
            )

        await self.job_service.mark_running(job)

        try:
            artifact = await self.artifact_loader.load(
                project_id=job.project_id,
                artifact_type=job.artifact_type,
                artifact_id=job.artifact_id,
                artifact_path=job.artifact_path,
            )

            await self.indexing_service.index(artifact)

            await self.job_service.mark_completed(job)

        except Exception as exc:
            await self.job_service.mark_failed(
                job,
                exc,
            )
            raise