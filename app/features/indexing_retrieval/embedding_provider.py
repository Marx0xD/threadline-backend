from functools import lru_cache

from app.features.indexing_retrieval.embeddings import EmbeddingService


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()