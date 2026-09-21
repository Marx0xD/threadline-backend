import hashlib
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

import app.features.indexing_retrieval.indexing_service as indexing_service_module
from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_service import IndexingService
from app.features.indexing_retrieval.models import IndexedDocument
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.indexing_retrieval.representations import (
    SemanticRepresentationBuilder,
)
from app.features.indexing_retrieval.schemas import (
    DatabaseInsightPayload,
    IndexableArtifact,
    SourceSymbolPayload,
)


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
ARTIFACT_ID = UUID("22222222-2222-2222-2222-222222222222")
SNAPSHOT_ID = UUID("33333333-3333-3333-3333-333333333333")
SOURCE_VERSION_KEY = UUID("44444444-4444-4444-4444-444444444444")
SEMANTIC_TEXT = "artifact_type: source_symbol\nname: process_payment"
EMBEDDING = [0.5] * 1024


def _artifact(*, artifact_path: str | None = None) -> IndexableArtifact:
    return IndexableArtifact(
        project_id=PROJECT_ID,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
        source_snapshot_id=SNAPSHOT_ID,
        source_version_key=SOURCE_VERSION_KEY,
        flow_id="flow-123",
        payload=SourceSymbolPayload(
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            name="process_payment",
            symbol_type="function",
            file_path="app/payments.py",
        ),
    )


def _document(**overrides) -> IndexedDocument:
    values = {
        "project_id": PROJECT_ID,
        "artifact_type": ArtifactType.SOURCE_SYMBOL,
        "artifact_id": ARTIFACT_ID,
        "artifact_path": None,
        "semantic_text": SEMANTIC_TEXT,
        "representation_version": 3,
        "content_hash": hashlib.sha256(SEMANTIC_TEXT.encode("utf-8")).hexdigest(),
        "embedding": [0.25] * 1024,
        "embedding_provider": "sentence-transformers",
        "embedding_model": "Qwen/Qwen3-Embedding-0.6B",
        "embedding_model_revision": EmbeddingService.MODEL_REVISION,
    }
    values.update(overrides)
    return IndexedDocument(**values)


def _service(existing_document=None):
    repository = AsyncMock(spec=IndexedDocumentRepository)
    repository.get_by_artifact.return_value = existing_document
    repository.create.side_effect = lambda document: document
    repository.update.side_effect = lambda document: document

    builder = Mock(spec=SemanticRepresentationBuilder)
    builder.VERSION = 3
    builder.build.return_value = SEMANTIC_TEXT

    embedding_service = Mock(spec=EmbeddingService)
    embedding_service.PROVIDER = "sentence-transformers"
    embedding_service.MODEL_NAME = "Qwen/Qwen3-Embedding-0.6B"
    embedding_service.MODEL_REVISION = EmbeddingService.MODEL_REVISION
    embedding_service.embed.return_value = EMBEDDING

    service = IndexingService(repository, builder, embedding_service)
    return service, repository, builder, embedding_service


@pytest.mark.asyncio
async def test_index_new_artifact_builds_embeds_and_creates_document():
    service, repository, builder, embedding_service = _service()
    artifact = _artifact()

    result = await service.index(artifact)

    builder.build.assert_called_once_with(artifact)
    embedding_service.embed.assert_called_once_with(SEMANTIC_TEXT)
    repository.create.assert_awaited_once_with(result)
    repository.update.assert_not_awaited()
    repository.get_by_artifact.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=ARTIFACT_ID,
        artifact_path=None,
    )
    assert result.project_id == PROJECT_ID
    assert result.artifact_type == ArtifactType.SOURCE_SYMBOL
    assert result.artifact_id == ARTIFACT_ID
    assert result.artifact_path is None
    assert result.semantic_text == SEMANTIC_TEXT
    assert result.representation_version == 3
    assert result.content_hash == hashlib.sha256(
        SEMANTIC_TEXT.encode("utf-8")
    ).hexdigest()
    assert result.embedding == EMBEDDING
    assert result.embedding_provider == "sentence-transformers"
    assert result.embedding_model == "Qwen/Qwen3-Embedding-0.6B"
    assert result.embedding_model_revision == EmbeddingService.MODEL_REVISION
    assert result.source_snapshot_id == SNAPSHOT_ID
    assert result.source_version_key == SOURCE_VERSION_KEY
    assert result.flow_id == "flow-123"


@pytest.mark.asyncio
async def test_index_new_nested_artifact_passes_path_to_lookup_and_create():
    service, repository, _, _ = _service()
    artifact_path = "raw_event.database.summary.insights[1]"
    artifact = IndexableArtifact(
        project_id=PROJECT_ID,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
        payload=DatabaseInsightPayload(
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            insight_type="slow_query",
            description="Repeated slow query",
        ),
    )

    result = await service.index(artifact)

    repository.get_by_artifact.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.DATABASE_INSIGHT,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )
    repository.create.assert_awaited_once_with(result)
    assert result.artifact_path == artifact_path


@pytest.mark.asyncio
async def test_index_same_model_revision_reuses_existing_embedding():
    existing = _document()
    service, repository, _, embedding_service = _service(existing)

    result = await service.index(_artifact())

    assert result is existing
    embedding_service.embed.assert_not_called()
    repository.create.assert_not_awaited()
    repository.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_index_changed_semantic_content_reembeds_and_updates(monkeypatch):
    artifact_path = "raw_event.database.insights[0]"
    existing = _document(
        artifact_path="stale.path",
        semantic_text="old semantic text",
        content_hash=hashlib.sha256(b"old semantic text").hexdigest(),
    )
    service, repository, _, embedding_service = _service(existing)
    indexed_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(indexing_service_module, "utc_now", lambda: indexed_at)

    result = await service.index(_artifact(artifact_path=artifact_path))

    assert result is existing
    embedding_service.embed.assert_called_once_with(SEMANTIC_TEXT)
    repository.update.assert_awaited_once_with(existing)
    repository.create.assert_not_awaited()
    assert existing.semantic_text == SEMANTIC_TEXT
    assert existing.content_hash == hashlib.sha256(
        SEMANTIC_TEXT.encode("utf-8")
    ).hexdigest()
    assert existing.embedding == EMBEDDING
    assert existing.artifact_path == artifact_path
    assert existing.indexed_at == indexed_at


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "stale_value"),
    [
        ("representation_version", 2),
        ("embedding_provider", "legacy-provider"),
        ("embedding_model", "legacy-model"),
    ],
)
async def test_index_changed_representation_or_model_metadata_reembeds(
    field,
    stale_value,
):
    existing = _document(**{field: stale_value})
    service, repository, _, embedding_service = _service(existing)

    result = await service.index(_artifact())

    assert result is existing
    embedding_service.embed.assert_called_once_with(SEMANTIC_TEXT)
    repository.update.assert_awaited_once_with(existing)
    assert existing.representation_version == 3
    assert existing.embedding_provider == "sentence-transformers"
    assert existing.embedding_model == "Qwen/Qwen3-Embedding-0.6B"


@pytest.mark.asyncio
async def test_index_different_model_revision_reembeds_and_persists_new_revision():
    existing = _document(embedding_model_revision="previous-revision")
    service, repository, _, embedding_service = _service(existing)

    result = await service.index(_artifact())

    assert result is existing
    embedding_service.embed.assert_called_once_with(SEMANTIC_TEXT)
    repository.update.assert_awaited_once_with(existing)
    repository.create.assert_not_awaited()
    assert existing.embedding == EMBEDDING
    assert existing.embedding_model_revision == EmbeddingService.MODEL_REVISION


def test_content_hash_is_deterministic_sha256_of_utf8_semantic_text():
    service, _, _, _ = _service()
    semantic_text = "artifact_type: source_symbol\nname: café_handler"
    expected = hashlib.sha256(semantic_text.encode("utf-8")).hexdigest()

    assert service._content_hash(semantic_text) == expected
    assert service._content_hash(semantic_text) == expected
