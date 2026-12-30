import uuid

from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.indexing_retrieval.schemas import RetrievalResult


class RetrievalService:
    def __init__(
        self,
        repository: IndexedDocumentRepository,
        embedding_service: EmbeddingService,
    ) -> None:
        self.repository = repository
        self.embedding_service = embedding_service

    async def retrieve(
        self,
        *,
        project_id: uuid.UUID,
        query: str,
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        try:
            results = await self.repository.search_similar(
                project_id=project_id,
                query_embedding=self.embedding_service.embed_query(query),
                top_k=top_k
            )
            return [
                RetrievalResult(
                    indexed_document_id=document.id,
                    project_id=document.project_id,
                    artifact_type=document.artifact_type,
                    artifact_id=document.artifact_id,
                    artifact_path=document.artifact_path,
                    semantic_text=document.semantic_text,
                    source_snapshot_id=document.source_snapshot_id,
                    source_version_key=document.source_version_key,
                    flow_id=document.flow_id,
                    distance=distance,
                )
                for document, distance in results
            ]
        except Exception as exc:
            raise RuntimeError("Failed to retrieve similar indexed documents.") from exc
