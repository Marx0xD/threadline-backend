from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.models import IndexedDocument
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.indexing_retrieval.retriever import RetrievalService
from app.features.indexing_retrieval.schemas import RetrievalResult


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
FIRST_ARTIFACT_ID = UUID("22222222-2222-2222-2222-222222222222")
SECOND_ARTIFACT_ID = UUID("33333333-3333-3333-3333-333333333333")
FIRST_DOCUMENT_ID = UUID("44444444-4444-4444-4444-444444444444")
SECOND_DOCUMENT_ID = UUID("55555555-5555-5555-5555-555555555555")
SNAPSHOT_ID = UUID("66666666-6666-6666-6666-666666666666")
SOURCE_VERSION_KEY = UUID("77777777-7777-7777-7777-777777777777")
QUERY_VECTOR = [0.25] * 1024


def _service():
    repository = AsyncMock(spec=IndexedDocumentRepository)
    embedding_service = Mock(spec=EmbeddingService)
    embedding_service.embed_query.return_value = QUERY_VECTOR
    repository.search_similar.return_value = []
    return (
        RetrievalService(repository, embedding_service),
        repository,
        embedding_service,
    )


def _document(**overrides) -> IndexedDocument:
    values = {
        "id": FIRST_DOCUMENT_ID,
        "project_id": PROJECT_ID,
        "artifact_type": ArtifactType.DATABASE_INSIGHT,
        "artifact_id": FIRST_ARTIFACT_ID,
        "artifact_path": "raw_event.database.summary.insights[1]",
        "semantic_text": "A repeated database query was observed.",
        "representation_version": 1,
        "content_hash": "a" * 64,
        "embedding": [0.5] * 1024,
        "embedding_provider": "sentence-transformers",
        "embedding_model": "Qwen/Qwen3-Embedding-0.6B",
        "source_snapshot_id": SNAPSHOT_ID,
        "source_version_key": SOURCE_VERSION_KEY,
        "flow_id": "flow-123",
    }
    values.update(overrides)
    return IndexedDocument(**values)


@pytest.mark.asyncio
async def test_retrieve_embeds_query_and_forwards_search_arguments():
    service, repository, embedding_service = _service()
    query = "why are payment queries slow?"

    result = await service.retrieve(
        project_id=PROJECT_ID,
        query=query,
        top_k=7,
    )

    assert result == []
    embedding_service.embed_query.assert_called_once_with(query)
    embedding_service.embed.assert_not_called()
    repository.search_similar.assert_awaited_once_with(
        project_id=PROJECT_ID,
        query_embedding=QUERY_VECTOR,
        top_k=7,
    )


@pytest.mark.asyncio
async def test_retrieve_maps_results_and_preserves_repository_order():
    service, repository, _ = _service()
    first_document = _document()
    second_document = _document(
        id=SECOND_DOCUMENT_ID,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=SECOND_ARTIFACT_ID,
        artifact_path=None,
        semantic_text="function process_payment in app/payments.py",
        content_hash="b" * 64,
        source_snapshot_id=None,
        source_version_key=None,
        flow_id=None,
    )
    repository.search_similar.return_value = [
        (second_document, 0.08),
        (first_document, 0.21),
    ]

    results = await service.retrieve(
        project_id=PROJECT_ID,
        query="payment database behavior",
        top_k=2,
    )

    assert results == [
        RetrievalResult(
            indexed_document_id=SECOND_DOCUMENT_ID,
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            artifact_id=SECOND_ARTIFACT_ID,
            artifact_path=None,
            semantic_text="function process_payment in app/payments.py",
            source_snapshot_id=None,
            source_version_key=None,
            flow_id=None,
            distance=0.08,
        ),
        RetrievalResult(
            indexed_document_id=FIRST_DOCUMENT_ID,
            project_id=PROJECT_ID,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=FIRST_ARTIFACT_ID,
            artifact_path="raw_event.database.summary.insights[1]",
            semantic_text="A repeated database query was observed.",
            source_snapshot_id=SNAPSHOT_ID,
            source_version_key=SOURCE_VERSION_KEY,
            flow_id="flow-123",
            distance=0.21,
        ),
    ]


@pytest.mark.asyncio
async def test_retrieve_returns_empty_list_for_no_matches():
    service, repository, _ = _service()
    repository.search_similar.return_value = []

    result = await service.retrieve(
        project_id=PROJECT_ID,
        query="missing artifact",
    )

    assert result == []


@pytest.mark.asyncio
async def test_retrieve_wraps_embedding_failure_without_searching_repository():
    service, repository, embedding_service = _service()
    error = ValueError("query embedding failed")
    embedding_service.embed_query.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await service.retrieve(
            project_id=PROJECT_ID,
            query="invalid query",
        )

    assert str(caught.value) == "Failed to retrieve similar indexed documents."
    assert caught.value.__cause__ is error
    repository.search_similar.assert_not_awaited()


@pytest.mark.asyncio
async def test_retrieve_wraps_repository_failure():
    service, repository, _ = _service()
    error = RuntimeError("vector search failed")
    repository.search_similar.side_effect = error

    with pytest.raises(RuntimeError) as caught:
        await service.retrieve(
            project_id=PROJECT_ID,
            query="payment failures",
        )

    assert str(caught.value) == "Failed to retrieve similar indexed documents."
    assert caught.value.__cause__ is error
