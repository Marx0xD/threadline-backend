import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.exceptions import (
    IndexedDocumentConflictError,
    IndexedDocumentPersistenceError,
)
from app.features.indexing_retrieval.models import IndexedDocument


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
    ) -> IndexedDocument | None:
        try:
            query = select(IndexedDocument).where(
                IndexedDocument.project_id == project_id,
                IndexedDocument.artifact_type == artifact_type,
                IndexedDocument.artifact_id == artifact_id,
            )

            result = await self.db.execute(query)
            return result.scalar_one_or_none()

        except Exception as e:
            raise IndexedDocumentPersistenceError(
                "Failed to retrieve indexed document by artifact."
            ) from e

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