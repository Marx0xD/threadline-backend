import hashlib

from app.common.time import utc_now
from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.models import IndexedDocument
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.indexing_retrieval.representations import (
    SemanticRepresentationBuilder,
)
from app.features.indexing_retrieval.schemas import IndexableArtifact


class IndexingService:
    def __init__(
        self,
        repository: IndexedDocumentRepository,
        builder: SemanticRepresentationBuilder,
        embedding_service: EmbeddingService,
    ) -> None:
        self.repository = repository
        self.builder = builder
        self.embedding_service = embedding_service


    async def index(
        self,
        artifact: IndexableArtifact,
    ) -> IndexedDocument:
        semantic_text = self.builder.build(artifact)
        content_hash = self._content_hash(semantic_text)
        
        existing_document = await self.repository.get_by_artifact(
            project_id=artifact.project_id,
            artifact_type=artifact.payload.artifact_type,
            artifact_id=artifact.artifact_id,
            artifact_path=artifact.artifact_path,
        )
        if (
            existing_document
            and existing_document.content_hash == content_hash
            and existing_document.representation_version == self.builder.VERSION
            and existing_document.embedding_provider == self.embedding_service.PROVIDER
            and existing_document.embedding_model == self.embedding_service.MODEL_NAME
            and existing_document.embedding_model_revision
            == self.embedding_service.MODEL_REVISION
        ):
            return existing_document
        embedding = self.embedding_service.embed(semantic_text)
        if (
            existing_document
        ):
            existing_document.semantic_text = semantic_text
            existing_document.content_hash = content_hash
            existing_document.representation_version = self.builder.VERSION
            existing_document.embedding = embedding
            existing_document.embedding_provider = self.embedding_service.PROVIDER
            existing_document.embedding_model = self.embedding_service.MODEL_NAME
            existing_document.embedding_model_revision = (
                self.embedding_service.MODEL_REVISION
            )
            existing_document.source_snapshot_id = artifact.source_snapshot_id
            existing_document.source_version_key = artifact.source_version_key
            existing_document.flow_id = artifact.flow_id
            existing_document.artifact_path = artifact.artifact_path
            existing_document.indexed_at = utc_now()

            return await self.repository.update(existing_document)
        
        document = IndexedDocument(
            project_id=artifact.project_id,
            artifact_type=artifact.payload.artifact_type,
            artifact_id=artifact.artifact_id,
            artifact_path=artifact.artifact_path,
            semantic_text=semantic_text,
            representation_version=self.builder.VERSION,
            content_hash=content_hash,
            embedding=embedding,
            embedding_provider=self.embedding_service.PROVIDER,
            embedding_model=self.embedding_service.MODEL_NAME,
            embedding_model_revision=self.embedding_service.MODEL_REVISION,
            source_snapshot_id=artifact.source_snapshot_id,
            source_version_key=artifact.source_version_key,
            flow_id=artifact.flow_id,
        )
        return await self.repository.create(document)
    def _content_hash(
        self,
        semantic_text: str,
    ) -> str:
        return hashlib.sha256(semantic_text.encode("utf-8")).hexdigest()
