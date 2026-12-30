import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.indexing_retrieval.enums import (
    ArtifactType,
    IndexingJobStatus,
)
from app.features.indexing_retrieval.exceptions import (
    IndexedDocumentConflictError,
    IndexedDocumentPersistenceError,
    IndexingJobConflictError,
    IndexingJobPersistenceError,
)
from app.features.indexing_retrieval.models import IndexedDocument, IndexingJob
from pgvector.sqlalchemy import Vector

class IndexedDocumentRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(
        self,
        indexed_document_id: uuid.UUID,
    ) -> IndexedDocument | None:
        try:
            query = select(IndexedDocument).where(
                IndexedDocument.id == indexed_document_id
            )

            result = await self.db.execute(query)
            return result.scalar_one_or_none()

        except Exception as e:
            raise IndexedDocumentPersistenceError(
                "Failed to retrieve indexed document by ID."
            ) from e

    async def get_by_artifact(
        self,
        project_id: uuid.UUID,
        artifact_type: ArtifactType,
        artifact_id: uuid.UUID,
        artifact_path: str | None = None,
    ) -> IndexedDocument | None:
        try:
            query = select(IndexedDocument).where(
                IndexedDocument.project_id == project_id,
                IndexedDocument.artifact_type == artifact_type,
                IndexedDocument.artifact_id == artifact_id,
                IndexedDocument.artifact_path == artifact_path,
            )

            result = await self.db.execute(query)
            return result.scalar_one_or_none()

        except Exception as e:
            raise IndexedDocumentPersistenceError(
                "Failed to retrieve indexed document by artifact."
            ) from e
            
    async def search_similar(
        self,
        *,
        project_id: uuid.UUID,
        query_embedding: list[float],
        top_k: int,
    ) -> list[tuple[IndexedDocument, float]]:
        """
        Return the nearest IndexedDocument rows for a project,
        ordered by cosine distance ascending.

        The returned value must include both:
        - IndexedDocument
        - distance/similarity value
        """
        try:
            distance = IndexedDocument.embedding.cosine_distance(query_embedding)
            query = (
                select(IndexedDocument, distance.label("distance"))
                .where(IndexedDocument.project_id == project_id)
                .order_by(distance.asc())
                .limit(top_k)
            )
            result = await self.db.execute(query)
            rows = result.all()
            return [
                (document, float(distance))
                for document, distance in rows
            ]
        except Exception as exc:
            raise IndexedDocumentPersistenceError(
                "Failed to search indexed documents."
            ) from exc

    async def create(
        self,
        document: IndexedDocument,
    ) -> IndexedDocument:
        try:
            self.db.add(document)

            await self.db.commit()
            await self.db.refresh(document)

            return document

        except IntegrityError as e:
            await self.db.rollback()

            raise IndexedDocumentConflictError(
                "Indexed document violates a database integrity constraint."
            ) from e

        except Exception as e:
            await self.db.rollback()

            raise IndexedDocumentPersistenceError(
                "Failed to create indexed document."
            ) from e

    async def update(
        self,
        document: IndexedDocument,
    ) -> IndexedDocument:
        try:
            await self.db.commit()
            await self.db.refresh(document)

            return document

        except IntegrityError as e:
            await self.db.rollback()

            raise IndexedDocumentConflictError(
                "Indexed document violates a database integrity constraint."
            ) from e

        except Exception as e:
            await self.db.rollback()

            raise IndexedDocumentPersistenceError(
                "Failed to update indexed document."
            ) from e

    async def delete(
        self,
        document: IndexedDocument,
    ) -> None:
        try:
            await self.db.delete(document)
            await self.db.commit()

        except Exception as e:
            await self.db.rollback()

            raise IndexedDocumentPersistenceError(
                "Failed to delete indexed document."
            ) from e
            
            

class IndexingJobRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(
        self,
        job_id: uuid.UUID,
    ) -> IndexingJob | None:
        try:
            query = select(IndexingJob).where(
                IndexingJob.id == job_id
            )

            result = await self.db.execute(query)
            return result.scalar_one_or_none()

        except Exception as e:
            raise IndexingJobPersistenceError(
                "Failed to retrieve indexing job by ID."
            ) from e

    async def get_by_artifact(
        self,
        project_id: uuid.UUID,
        artifact_type: ArtifactType,
        artifact_id: uuid.UUID,
    ) -> list[IndexingJob]:
        try:
            query = (
                select(IndexingJob)
                .where(
                    IndexingJob.project_id == project_id,
                    IndexingJob.artifact_type == artifact_type,
                    IndexingJob.artifact_id == artifact_id,
                )
                .order_by(IndexingJob.created_at.desc())
            )

            result = await self.db.execute(query)
            return list(result.scalars().all())

        except Exception as e:
            raise IndexingJobPersistenceError(
                "Failed to retrieve indexing jobs by artifact."
            ) from e

    async def get_by_status(
        self,
        status: IndexingJobStatus,
        limit: int = 100,
    ) -> list[IndexingJob]:
        try:
            query = (
                select(IndexingJob)
                .where(IndexingJob.status == status)
                .order_by(IndexingJob.created_at.asc())
                .limit(limit)
            )

            result = await self.db.execute(query)
            return list(result.scalars().all())

        except Exception as e:
            raise IndexingJobPersistenceError(
                "Failed to retrieve indexing jobs by status."
            ) from e

    async def create(
        self,
        job: IndexingJob,
    ) -> IndexingJob:
        try:
            self.db.add(job)

            await self.db.commit()
            await self.db.refresh(job)

            return job

        except IntegrityError as e:
            await self.db.rollback()
            raise IndexingJobConflictError(
                "Indexing job violates a database integrity constraint."
            ) from e

        except Exception as e:
            await self.db.rollback()
            raise IndexingJobPersistenceError(
                "Failed to create indexing job."
            ) from e

    async def update(
        self,
        job: IndexingJob,
    ) -> IndexingJob:
        try:
            await self.db.commit()
            await self.db.refresh(job)

            return job

        except IntegrityError as e:
            await self.db.rollback()
            raise IndexingJobConflictError(
                "Indexing job violates a database integrity constraint."
            ) from e

        except Exception as e:
            await self.db.rollback()
            raise IndexingJobPersistenceError(
                "Failed to update indexing job."
            ) from e

    async def delete(
        self,
        job: IndexingJob,
    ) -> None:
        try:
            await self.db.delete(job)
            await self.db.commit()

        except Exception as e:
            await self.db.rollback()
            raise IndexingJobPersistenceError(
                "Failed to delete indexing job."
            ) from e

