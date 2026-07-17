from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.features.ingestion.service as service_module
from app.features.ingestion.schemas import EventBatchRequest
from app.features.ingestion.service import IngestionService


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeDb:
    def begin(self):
        return FakeTransaction()

    async def rollback(self):
        return None


class FakeProjectService:
    ingestion_key = None
    raw_key = None

    def __init__(self, db):
        self.db = db

    async def resolve_ingestion_key(self, raw_ingestion_key: str):
        FakeProjectService.raw_key = raw_ingestion_key
        return FakeProjectService.ingestion_key


class FakeRepository:
    def __init__(self):
        self.saved_events = None
        self.saved_project_id = None
        self.saved_ingestion_key_id = None

    async def save_events(
        self,
        extracted_events,
        project_id,
        ingestion_key_id,
    ):
        self.saved_events = extracted_events
        self.saved_project_id = project_id
        self.saved_ingestion_key_id = ingestion_key_id
        return []


@pytest.mark.asyncio
async def test_ingest_batch_saves_events_with_resolved_project_and_key_ids(
    monkeypatch,
):
    project_id = uuid4()
    ingestion_key_id = uuid4()
    extracted_event = object()
    fake_repository = FakeRepository()
    FakeProjectService.ingestion_key = SimpleNamespace(
        id=ingestion_key_id,
        project_id_fk=project_id,
    )

    monkeypatch.setattr(service_module, "ThreadlineProjectService", FakeProjectService)
    monkeypatch.setattr(
        service_module,
        "validate_event_batch",
        lambda payload: SimpleNamespace(valid=True, errors=[]),
    )
    monkeypatch.setattr(
        service_module.Deduplicator,
        "deduplicate_events",
        lambda events: SimpleNamespace(duplicate_count=0),
    )
    monkeypatch.setattr(
        service_module.EventClassifier,
        "classify_events",
        lambda dedupe_result: ["classified"],
    )
    monkeypatch.setattr(
        service_module.Normalizer,
        "normalize_classified_events",
        lambda classified_events: ["normalized"],
    )
    monkeypatch.setattr(
        service_module.EventExtractor,
        "extract_events",
        lambda normalized_events, sdk_name, sdk_version: [extracted_event],
    )

    service = IngestionService(FakeDb())
    service.repository = fake_repository

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    assert FakeProjectService.raw_key == "raw-project-key"
    assert fake_repository.saved_events == [extracted_event]
    assert fake_repository.saved_project_id == project_id
    assert fake_repository.saved_ingestion_key_id == ingestion_key_id


@pytest.mark.asyncio
async def test_ingest_batch_rejects_invalid_project_key(monkeypatch):
    FakeProjectService.ingestion_key = None

    monkeypatch.setattr(service_module, "ThreadlineProjectService", FakeProjectService)
    monkeypatch.setattr(
        service_module,
        "validate_event_batch",
        lambda payload: SimpleNamespace(valid=True, errors=[]),
    )

    service = IngestionService(FakeDb())

    response = await service.ingest_batch(
        EventBatchRequest(project_key="bad-project-key", events=[])
    )

    assert response.accepted is False
    assert response.message == "Ingestion rejected because the project key is invalid."
    assert response.errors == ["Invalid project key."]
