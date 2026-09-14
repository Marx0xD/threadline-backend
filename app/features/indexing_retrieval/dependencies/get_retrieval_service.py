from functools import lru_cache
from typing import Annotated

from app.database.session import get_db_session
from app.features.indexing_retrieval.embedding_provider import get_embedding_service
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.indexing_retrieval.retriever import RetrievalService
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession


def get_retrieval_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
):
    embedding_service = get_embedding_service()
    repository = IndexedDocumentRepository(db)
    return RetrievalService(repository, embedding_service)

RetrievalServiceDep =Annotated[
    RetrievalService,
    Depends(get_retrieval_service)
]