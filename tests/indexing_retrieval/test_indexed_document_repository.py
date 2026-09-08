from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.exceptions import (
    IndexedDocumentConflictError,
    IndexedDocumentPersistenceError,
)
from app.features.indexing_retrieval.models import IndexedDocument
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.threadline_project.models import ThreadlineProject


EMBEDDING = [0.0] * 1024


async def _create_project(db_session: AsyncSession) -> ThreadlineProject:
    project = ThreadlineProject(
        project_name="Indexing Retrieval Test",
        project_id=f"indexing-retrieval-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    return project


def _document(project_id, **overrides) -> IndexedDocument:
    values = {
        "project_id": project_id,
        "artifact_type": ArtifactType.SOURCE_SYMBOL,
        "artifact_id": uuid4(),
        "artifact_path": None,
        "semantic_text": "Processes a payment request.",
        "representation_version": 1,
        "content_hash": "a" * 64,
        "embedding": EMBEDDING.copy(),
        "embedding_provider": "test-provider",
        "embedding_model": "test-embedding-model",
        "embedding_model_revision": "revision-1",
    }
    values.update(overrides)
    return IndexedDocument(**values)


@pytest.mark.asyncio
async def test_create_persists_and_returns_document_with_generated_fields(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    document = _document(project.id)

    created = await repo.create(document)
    result = await db_session.execute(
        select(IndexedDocument).where(IndexedDocument.id == created.id)
    )
    saved = result.scalar_one()

    assert created is document
    assert saved.id == created.id
    assert saved.semantic_text == "Processes a payment request."
    assert saved.artifact_path is None
    assert created.id is not None
    assert created.indexed_at is not None
    assert created.created_at is not None
    assert created.updated_at is not None


@pytest.mark.asyncio
async def test_get_by_id_returns_matching_document(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    created = await repo.create(_document(project.id))

    found = await repo.get_by_id(created.id)

    assert found is not None
    assert found.id == created.id


@pytest.mark.asyncio
async def test_get_by_id_returns_none_for_missing_id(db_session):
    repo = IndexedDocumentRepository(db_session)

    assert await repo.get_by_id(uuid4()) is None


@pytest.mark.asyncio
async def test_get_by_artifact_matches_complete_identity(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    created = await repo.create(_document(project.id))

    found = await repo.get_by_artifact(
        created.project_id,
        created.artifact_type,
        created.artifact_id,
        created.artifact_path,
    )

    assert found is not None
    assert found.id == created.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mismatched_component",
    ["project_id", "artifact_type", "artifact_id", "artifact_path"],
)
async def test_get_by_artifact_returns_none_when_identity_component_differs(
    db_session,
    mismatched_component,
):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    other_project = await _create_project(db_session)
    created = await repo.create(_document(project.id))
    identity = {
        "project_id": created.project_id,
        "artifact_type": created.artifact_type,
        "artifact_id": created.artifact_id,
        "artifact_path": created.artifact_path,
    }
    replacements = {
        "project_id": other_project.id,
        "artifact_type": ArtifactType.SOURCE_ROUTE,
        "artifact_id": uuid4(),
        "artifact_path": "raw_event.database.insights[0]",
    }
    identity[mismatched_component] = replacements[mismatched_component]

    found = await repo.get_by_artifact(**identity)

    assert found is None


@pytest.mark.asyncio
async def test_create_duplicate_top_level_artifact_raises_conflict(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    artifact_id = uuid4()
    await repo.create(_document(project.id, artifact_id=artifact_id))

    with pytest.raises(IndexedDocumentConflictError):
        await repo.create(_document(project.id, artifact_id=artifact_id))


@pytest.mark.asyncio
async def test_create_and_get_nested_artifact_by_explicit_path(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    artifact_path = "raw_event.database.insights[0]"
    created = await repo.create(
        _document(
            project.id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_path=artifact_path,
        )
    )

    found = await repo.get_by_artifact(
        created.project_id,
        created.artifact_type,
        created.artifact_id,
        artifact_path,
    )

    assert found is not None
    assert found.id == created.id
    assert found.artifact_path == artifact_path


@pytest.mark.asyncio
async def test_same_parent_artifact_with_different_paths_can_coexist(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    artifact_id = uuid4()
    first = await repo.create(
        _document(
            project.id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=artifact_id,
            artifact_path="raw_event.database.insights[0]",
        )
    )
    second = await repo.create(
        _document(
            project.id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=artifact_id,
            artifact_path="raw_event.database.insights[1]",
        )
    )
    found_first = await repo.get_by_artifact(
        project.id,
        ArtifactType.DATABASE_INSIGHT,
        artifact_id,
        "raw_event.database.insights[0]",
    )
    found_second = await repo.get_by_artifact(
        project.id,
        ArtifactType.DATABASE_INSIGHT,
        artifact_id,
        "raw_event.database.insights[1]",
    )

    assert first.id != second.id
    assert found_first is not None
    assert found_first.id == first.id
    assert found_second is not None
    assert found_second.id == second.id


@pytest.mark.asyncio
async def test_duplicate_nested_artifact_path_raises_conflict(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    artifact_id = uuid4()
    artifact_path = "raw_event.database.scope.insights[0]"
    await repo.create(
        _document(
            project.id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=artifact_id,
            artifact_path=artifact_path,
        )
    )

    with pytest.raises(IndexedDocumentConflictError):
        await repo.create(
            _document(
                project.id,
                artifact_type=ArtifactType.DATABASE_INSIGHT,
                artifact_id=artifact_id,
                artifact_path=artifact_path,
            )
        )


@pytest.mark.asyncio
async def test_update_persists_modified_fields(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    created = await repo.create(_document(project.id))
    created.semantic_text = "Processes and validates a payment request."
    created.content_hash = "b" * 64

    updated = await repo.update(created)
    document_id = created.id
    db_session.expire_all()
    result = await db_session.execute(
        select(IndexedDocument).where(IndexedDocument.id == document_id)
    )
    saved = result.scalar_one()

    assert updated is created
    assert saved.semantic_text == "Processes and validates a payment request."
    assert saved.content_hash == "b" * 64


@pytest.mark.asyncio
async def test_delete_removes_existing_document(db_session):
    repo = IndexedDocumentRepository(db_session)
    project = await _create_project(db_session)
    created = await repo.create(_document(project.id))

    await repo.delete(created)

    assert await repo.get_by_id(created.id) is None


@pytest.mark.asyncio
async def test_get_by_id_translates_sqlalchemy_failure_to_persistence_error():
    db = AsyncMock(spec=AsyncSession)
    db.execute.side_effect = SQLAlchemyError("database unavailable")
    repo = IndexedDocumentRepository(db)

    with pytest.raises(IndexedDocumentPersistenceError) as exc_info:
        await repo.get_by_id(uuid4())

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)
