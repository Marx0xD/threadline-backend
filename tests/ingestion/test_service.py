from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call
from uuid import uuid4

import pytest

import app.features.ingestion.dependencies.ingestion_service_dep as dependency_module
import app.features.ingestion.service as service_module
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_dispatch import (
    IndexingJobDispatcher,
)
from app.features.ingestion.dependencies.ingestion_service_dep import (
    get_ingestion_service,
)
from app.features.ingestion.schemas import EventBatchRequest, SidecarAckResponse
from app.features.ingestion.service import IngestionService


class FakeTransaction:
    def __init__(self, events):
        self.events = events

    async def __aenter__(self):
        self.events.append("transaction_started")
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.events.append(
            "transaction_rolled_back" if exc_type else "transaction_committed"
        )
        return False


class FakeDb:
    def __init__(self):
        self.events = []

    def begin(self):
        return FakeTransaction(self.events)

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
    def __init__(self, events=None):
        self.events = events if events is not None else []
        self.saved_events = None
        self.events_to_return = []
        self.persistence_error = None
        self.saved_project_id = None
        self.saved_ingestion_key_id = None

    async def save_events(
        self,
        extracted_events,
        project_id,
        ingestion_key_id,
    ):
        self.events.append("persistence_attempted")
        if self.persistence_error is not None:
            raise self.persistence_error
        self.saved_events = extracted_events
        self.saved_project_id = project_id
        self.saved_ingestion_key_id = ingestion_key_id
        self.events.append("events_persisted")
        return self.events_to_return


def configure_ingestion_pipeline(monkeypatch, extracted_events=None):
    if extracted_events is None:
        extracted_events = [object()]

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
        lambda normalized_events, sdk_name, sdk_version: extracted_events,
    )


def make_service(monkeypatch, *, saved_events, project_id=None):
    project_id = project_id or uuid4()
    ingestion_key_id = uuid4()
    FakeProjectService.ingestion_key = SimpleNamespace(
        id=ingestion_key_id,
        project_id_fk=project_id,
    )
    configure_ingestion_pipeline(monkeypatch)
    db = FakeDb()
    dispatcher = AsyncMock(spec=IndexingJobDispatcher)
    repository = FakeRepository(db.events)
    repository.events_to_return = saved_events
    service = IngestionService(db, dispatcher)
    service.repository = repository
    return service, db, repository, dispatcher


def saved_runtime_event(
    *,
    project_id=None,
    runtime_event_id=None,
    has_error=False,
    raw_event=None,
):
    return SimpleNamespace(
        id=runtime_event_id or uuid4(),
        project_id=project_id or uuid4(),
        has_error=has_error,
        raw_event=raw_event if raw_event is not None else {},
    )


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

    dispatcher = AsyncMock(spec=IndexingJobDispatcher)
    service = IngestionService(FakeDb(), dispatcher)
    service.repository = fake_repository

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    assert FakeProjectService.raw_key == "raw-project-key"
    assert fake_repository.saved_events == [extracted_event]
    assert fake_repository.saved_project_id == project_id
    assert fake_repository.saved_ingestion_key_id == ingestion_key_id
    dispatcher.create_and_enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_ingest_batch_rejects_invalid_project_key(monkeypatch):
    FakeProjectService.ingestion_key = None

    monkeypatch.setattr(service_module, "ThreadlineProjectService", FakeProjectService)
    monkeypatch.setattr(
        service_module,
        "validate_event_batch",
        lambda payload: SimpleNamespace(valid=True, errors=[]),
    )

    dispatcher = AsyncMock(spec=IndexingJobDispatcher)
    service = IngestionService(FakeDb(), dispatcher)

    response = await service.ingest_batch(
        EventBatchRequest(project_key="bad-project-key", events=[])
    )

    assert response.accepted is False
    assert response.message == "Ingestion rejected because the project key is invalid."
    assert response.errors == ["Invalid project key."]
    dispatcher.create_and_enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_committed_runtime_error_dispatches_exact_indexing_identity(
    monkeypatch,
):
    project_id = uuid4()
    runtime_event_id = uuid4()
    saved_event = saved_runtime_event(
        runtime_event_id=runtime_event_id,
        project_id=project_id,
        has_error=True,
    )
    service, db, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
        project_id=project_id,
    )
    dispatcher.create_and_enqueue.side_effect = lambda **kwargs: db.events.append(
        "indexing_dispatched"
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    dispatcher.create_and_enqueue.assert_awaited_once_with(
        project_id=project_id,
        artifact_type=ArtifactType.RUNTIME_ERROR,
        artifact_id=runtime_event_id,
        artifact_path=None,
    )
    assert db.events == [
        "transaction_started",
        "persistence_attempted",
        "events_persisted",
        "transaction_committed",
        "indexing_dispatched",
    ]


@pytest.mark.asyncio
async def test_non_error_runtime_event_does_not_dispatch(monkeypatch):
    saved_event = saved_runtime_event(
        has_error=False,
    )
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    dispatcher.create_and_enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_multiple_runtime_errors_dispatch_independently(monkeypatch):
    project_id = uuid4()
    first_event_id = uuid4()
    second_event_id = uuid4()
    saved_events = [
        saved_runtime_event(
            runtime_event_id=first_event_id,
            project_id=project_id,
            has_error=True,
        ),
        saved_runtime_event(
            project_id=project_id,
            has_error=False,
        ),
        saved_runtime_event(
            runtime_event_id=second_event_id,
            project_id=project_id,
            has_error=True,
        ),
    ]
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=saved_events,
        project_id=project_id,
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    assert dispatcher.create_and_enqueue.await_args_list == [
        call(
            project_id=project_id,
            artifact_type=ArtifactType.RUNTIME_ERROR,
            artifact_id=first_event_id,
            artifact_path=None,
        ),
        call(
            project_id=project_id,
            artifact_type=ArtifactType.RUNTIME_ERROR,
            artifact_id=second_event_id,
            artifact_path=None,
        ),
    ]


@pytest.mark.asyncio
async def test_persistence_failure_does_not_dispatch_indexing(monkeypatch):
    saved_event = saved_runtime_event(
        has_error=True,
    )
    service, db, repository, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
    )
    repository.persistence_error = RuntimeError("database unavailable")

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is False
    dispatcher.create_and_enqueue.assert_not_awaited()
    assert db.events[-1] == "transaction_rolled_back"


@pytest.mark.asyncio
async def test_dispatch_failure_preserves_success_and_attempts_remaining_errors(
    monkeypatch,
    capsys,
):
    project_id = uuid4()
    first_event_id = uuid4()
    second_event_id = uuid4()
    saved_events = [
        saved_runtime_event(
            runtime_event_id=first_event_id,
            project_id=project_id,
            has_error=True,
        ),
        saved_runtime_event(
            runtime_event_id=second_event_id,
            project_id=project_id,
            has_error=True,
        ),
    ]
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=saved_events,
        project_id=project_id,
    )
    dispatcher.create_and_enqueue.side_effect = [
        RuntimeError("broker unavailable"),
        None,
    ]

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    assert dispatcher.create_and_enqueue.await_count == 2
    assert (
        f"runtime_event_id={first_event_id}" in capsys.readouterr().out
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("raw_event", "artifact_path"),
    [
        (
            {"database": {"insights": [{"insight_type": "SLOW_QUERY"}]}},
            "raw_event.database.insights[0]",
        ),
        (
            {
                "database": {
                    "summary": {
                        "insights": [{"insight_type": "REPEATED_QUERY"}]
                    }
                }
            },
            "raw_event.database.summary.insights[0]",
        ),
        (
            {
                "database": {
                    "scope": {
                        "insights": [
                            {"insight_type": "POSSIBLE_N_PLUS_ONE"}
                        ]
                    }
                }
            },
            "raw_event.database.scope.insights[0]",
        ),
    ],
    ids=["direct", "summary", "scope"],
)
async def test_database_insight_dispatches_exact_nested_identity(
    monkeypatch,
    raw_event,
    artifact_path,
):
    project_id = uuid4()
    runtime_event_id = uuid4()
    saved_event = saved_runtime_event(
        project_id=project_id,
        runtime_event_id=runtime_event_id,
        raw_event=raw_event,
    )
    service, db, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
        project_id=project_id,
    )
    dispatcher.create_and_enqueue.side_effect = lambda **kwargs: db.events.append(
        "indexing_dispatched"
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    dispatcher.create_and_enqueue.assert_awaited_once_with(
        project_id=project_id,
        artifact_type=ArtifactType.DATABASE_INSIGHT,
        artifact_id=runtime_event_id,
        artifact_path=artifact_path,
    )
    assert db.events.index("transaction_committed") < db.events.index(
        "indexing_dispatched"
    )


@pytest.mark.asyncio
async def test_multiple_summary_insights_dispatch_with_exact_indexes(monkeypatch):
    project_id = uuid4()
    runtime_event_id = uuid4()
    saved_event = saved_runtime_event(
        project_id=project_id,
        runtime_event_id=runtime_event_id,
        raw_event={
            "database": {
                "summary": {
                    "insights": [
                        {"insight_type": "SLOW_QUERY"},
                        {"insight_type": "REPEATED_QUERY"},
                    ]
                }
            }
        },
    )
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
        project_id=project_id,
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    assert dispatcher.create_and_enqueue.await_args_list == [
        call(
            project_id=project_id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=runtime_event_id,
            artifact_path="raw_event.database.summary.insights[0]",
        ),
        call(
            project_id=project_id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=runtime_event_id,
            artifact_path="raw_event.database.summary.insights[1]",
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw_event",
    [
        {},
        {
            "database": {
                "summary": {"insights": []},
                "scope": {"insights": []},
            }
        },
        {"database": {"insights": [], "scope": {"insights": []}}},
        {
            "database": {
                "insights": [],
                "summary": {},
                "scope": {"insights": []},
            }
        },
        {"database": {"insights": [], "summary": {"insights": []}}},
        {
            "database": {
                "insights": [],
                "summary": {"insights": []},
                "scope": {},
            }
        },
    ],
    ids=[
        "no-database",
        "database-without-direct-insights",
        "no-summary",
        "summary-without-insights",
        "no-scope",
        "scope-without-insights",
    ],
)
async def test_missing_optional_database_structures_do_not_dispatch(
    monkeypatch,
    raw_event,
):
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_runtime_event(raw_event=raw_event)],
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    dispatcher.create_and_enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_non_list_database_insight_values_are_ignored(monkeypatch):
    saved_event = saved_runtime_event(
        raw_event={
            "database": {
                "insights": {"insight_type": "SLOW_QUERY"},
                "summary": {"insights": "invalid"},
                "scope": {"insights": 3},
            }
        }
    )
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
    )

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response.accepted is True
    dispatcher.create_and_enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_database_insight_dispatch_failure_preserves_ack_and_continues(
    monkeypatch,
    capsys,
):
    project_id = uuid4()
    runtime_event_id = uuid4()
    saved_event = saved_runtime_event(
        project_id=project_id,
        runtime_event_id=runtime_event_id,
        raw_event={
            "database": {
                "insights": [
                    {"insight_type": "SLOW_QUERY"},
                    {"insight_type": "REPEATED_QUERY"},
                ]
            }
        },
    )
    service, _, _, dispatcher = make_service(
        monkeypatch,
        saved_events=[saved_event],
        project_id=project_id,
    )
    dispatcher.create_and_enqueue.side_effect = [
        RuntimeError("broker unavailable"),
        None,
    ]

    response = await service.ingest_batch(
        EventBatchRequest(project_key="raw-project-key", events=[])
    )

    assert response == SidecarAckResponse(
        accepted=True,
        received_count=0,
        failed_count=0,
        message=(
            "Ingestion successful. Stored 1 event(s). "
            "Skipped 0 duplicate event(s)."
        ),
        errors=[],
    )
    assert dispatcher.create_and_enqueue.await_args_list == [
        call(
            project_id=project_id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=runtime_event_id,
            artifact_path="raw_event.database.insights[0]",
        ),
        call(
            project_id=project_id,
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            artifact_id=runtime_event_id,
            artifact_path="raw_event.database.insights[1]",
        ),
    ]
    output = capsys.readouterr().out
    assert f"runtime_event_id={runtime_event_id}" in output
    assert "artifact_path=raw_event.database.insights[0]" in output


def test_ingestion_dependency_composes_and_injects_indexing_dispatcher(
    monkeypatch,
):
    db = Mock()
    indexing_job_service = Mock()
    indexing_job_dispatcher = Mock()
    job_service_factory = Mock(return_value=indexing_job_service)
    dispatcher_factory = Mock(return_value=indexing_job_dispatcher)
    monkeypatch.setattr(
        dependency_module,
        "IndexingJobService",
        job_service_factory,
    )
    monkeypatch.setattr(
        dependency_module,
        "IndexingJobDispatcher",
        dispatcher_factory,
    )

    service = get_ingestion_service(db)

    job_service_factory.assert_called_once_with(db)
    dispatcher_factory.assert_called_once_with(indexing_job_service)
    assert service.db is db
    assert service.indexing_job_dispatcher is indexing_job_dispatcher


def test_ingestion_feature_has_no_direct_taskiq_dispatch() -> None:
    ingestion_directory = Path(service_module.__file__).parent

    for module_path in ingestion_directory.rglob("*.py"):
        assert ".kiq(" not in module_path.read_text(encoding="utf-8")
