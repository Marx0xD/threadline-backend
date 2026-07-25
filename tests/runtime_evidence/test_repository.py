from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.features.ingestion.models import RawRuntimeEvent
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository
from app.features.threadline_project.models import ThreadlineProject

PROJECT_ID = UUID("00000000-0000-0000-0000-000000000123")


class FakeScalarResult:
    def __init__(self, values: list[object]) -> None:
        self.values = values

    def all(self) -> list[object]:
        return self.values


class FakeExecuteResult:
    def __init__(self, values: list[object]) -> None:
        self.values = values

    def scalars(self) -> FakeScalarResult:
        return FakeScalarResult(self.values)

    def mappings(self) -> "FakeExecuteResult":
        return self

    def all(self) -> list[object]:
        return self.values


class FakeDbSession:
    def __init__(self, values: list[object]) -> None:
        self.values = values
        self.statement = None

    async def execute(self, statement: object) -> FakeExecuteResult:
        self.statement = statement
        return FakeExecuteResult(self.values)


class FailingDbSession:
    async def execute(self, statement: object) -> None:
        raise SQLAlchemyError("database unavailable")


async def _captured_statement(method_name: str) -> object:
    db = FakeDbSession([])
    repository = RuntimeEvidenceRepository(db)
    method = getattr(repository, method_name)

    if method_name == "events_by_project_and_correlation_id":
        await method(project_id=PROJECT_ID, correlation_id="corr-1")
    else:
        await method(project_id=PROJECT_ID, flow_id="flow-1")

    return db.statement


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method_name",
    [
        "events_by_project_and_flow_id",
        "events_by_project_and_correlation_id",
        "error_events_by_project_and_flow_id",
    ],
)
async def test_event_queries_use_stable_timestamp_ordering(method_name: str) -> None:
    statement = await _captured_statement(method_name)

    assert [
        str(clause)
        for clause in statement._order_by_clauses
    ] == [
        "raw_runtime_events.event_timestamp ASC",
        "raw_runtime_events.received_at ASC",
        "raw_runtime_events.id ASC",
    ]


@pytest.mark.asyncio
async def test_recent_flows_return_plain_summary_dicts() -> None:
    started_at = datetime(2026, 1, 1, tzinfo=UTC)
    last_event_at = datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
    db = FakeDbSession(
        [
            {
                "flow_id": "flow-1",
                "service_name": "orders-api",
                "environment": "test",
                "started_at": started_at,
                "last_event_at": last_event_at,
                "event_count": 2,
                "has_error": False,
                "is_terminal": True,
            }
        ]
    )

    repository = RuntimeEvidenceRepository(db)

    rows = await repository.recent_flows_by_project_id(
        project_id=PROJECT_ID,
        limit=10,
    )

    assert rows == [
        {
            "flow_id": "flow-1",
            "service_name": "orders-api",
            "environment": "test",
            "started_at": started_at,
            "last_event_at": last_event_at,
            "event_count": 2,
            "has_error": False,
            "is_terminal": True,
        }
    ]
    assert db.statement is not None


@pytest.mark.asyncio
async def test_correlation_query_wraps_database_errors_with_correlation_id() -> None:
    with pytest.raises(RuntimeError, match="correlation_id=corr-1") as exc_info:
        repository = RuntimeEvidenceRepository(FailingDbSession())
        await repository.events_by_project_and_correlation_id(
            project_id=PROJECT_ID,
            correlation_id="corr-1",
        )

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)


@pytest.mark.asyncio
async def test_recent_flows_wraps_database_errors() -> None:
    with pytest.raises(RuntimeError, match="Failed to fetch recent runtime flows"):
        repository = RuntimeEvidenceRepository(FailingDbSession())
        await repository.recent_flows_by_project_id(project_id=PROJECT_ID)


def _runtime_event(
    *,
    project_id: UUID,
    event_id: str,
    has_error: bool,
    minute: int,
    source_version_key: UUID | None = None,
    flow_id: str = "shared-flow",
    correlation_id: str = "shared-correlation",
    received_at: datetime | None = None,
    event_uuid: UUID | None = None,
) -> RawRuntimeEvent:
    return RawRuntimeEvent(
        id=event_uuid or uuid4(),
        sdk_name="threadline-python",
        sdk_version="1.0",
        received_at=received_at or datetime(2026, 1, 1, 1, minute, tzinfo=UTC),
        event_id=event_id,
        event_kind="http.server",
        status="error" if has_error else "ok",
        event_family="http",
        event_phase="completed",
        service_name="orders-api",
        environment="test",
        flow_id=flow_id,
        correlation_id=correlation_id,
        event_timestamp=datetime(2026, 1, 1, 0, minute, tzinfo=UTC),
        has_error=has_error,
        is_terminal=True,
        raw_event={},
        indexed_fields={},
        metadata_json={},
        project_id=project_id,
        source_version_key=source_version_key,
    )


@pytest.mark.asyncio
async def test_recent_flow_uses_source_version_key_from_latest_event(
    db_session,
) -> None:
    project = ThreadlineProject(
        project_name="Latest source version project",
        project_id=f"latest-source-version-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    key_a = uuid4()
    key_b = uuid4()
    db_session.add_all(
        [
            _runtime_event(
                project_id=project.id,
                event_id=f"earlier-{uuid4()}",
                has_error=True,
                minute=1,
                source_version_key=key_a,
                flow_id="latest-source-version-flow",
            ),
            _runtime_event(
                project_id=project.id,
                event_id=f"later-{uuid4()}",
                has_error=False,
                minute=2,
                source_version_key=key_b,
                flow_id="latest-source-version-flow",
            ),
        ]
    )
    await db_session.flush()

    rows = await RuntimeEvidenceRepository(db_session).recent_flows_by_project_id(
        project_id=project.id
    )

    assert len(rows) == 1
    assert rows[0]["flow_id"] == "latest-source-version-flow"
    assert rows[0]["event_count"] == 2
    assert rows[0]["started_at"] == datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
    assert rows[0]["last_event_at"] == datetime(2026, 1, 1, 0, 2, tzinfo=UTC)
    assert rows[0]["has_error"] is True
    assert rows[0]["is_terminal"] is True
    assert rows[0]["source_version_key"] == key_b


@pytest.mark.asyncio
async def test_recent_flow_source_version_key_uses_received_at_then_id_ties(
    db_session,
) -> None:
    project = ThreadlineProject(
        project_name="Latest source version tie project",
        project_id=f"latest-source-version-tie-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    event_timestamp_minute = 5
    earlier_received_key = uuid4()
    lower_id_key = uuid4()
    higher_id_key = uuid4()
    lower_id = UUID(int=1)
    higher_id = UUID(int=2)
    later_received_at = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)
    db_session.add_all(
        [
            _runtime_event(
                project_id=project.id,
                event_id=f"earlier-received-{uuid4()}",
                has_error=False,
                minute=event_timestamp_minute,
                source_version_key=earlier_received_key,
                flow_id="tie-flow",
                received_at=datetime(2026, 1, 1, 1, 0, tzinfo=UTC),
            ),
            _runtime_event(
                project_id=project.id,
                event_id=f"lower-id-{uuid4()}",
                has_error=False,
                minute=event_timestamp_minute,
                source_version_key=lower_id_key,
                flow_id="tie-flow",
                received_at=later_received_at,
                event_uuid=lower_id,
            ),
            _runtime_event(
                project_id=project.id,
                event_id=f"higher-id-{uuid4()}",
                has_error=False,
                minute=event_timestamp_minute,
                source_version_key=higher_id_key,
                flow_id="tie-flow",
                received_at=later_received_at,
                event_uuid=higher_id,
            ),
        ]
    )
    await db_session.flush()

    rows = await RuntimeEvidenceRepository(db_session).recent_flows_by_project_id(
        project_id=project.id
    )

    assert len(rows) == 1
    assert rows[0]["event_count"] == 3
    assert rows[0]["source_version_key"] == higher_id_key


@pytest.mark.asyncio
async def test_project_scoped_queries_isolate_shared_flow_and_correlation_ids(
    db_session,
) -> None:
    project_a = ThreadlineProject(
        project_name="Project A",
        project_id=f"project-a-{uuid4()}",
    )
    project_b = ThreadlineProject(
        project_name="Project B",
        project_id=f"project-b-{uuid4()}",
    )
    db_session.add_all([project_a, project_b])
    await db_session.flush()
    project_a_key = uuid4()
    project_b_key = uuid4()

    event_a_1 = _runtime_event(
        project_id=project_a.id,
        event_id=f"event-a-1-{uuid4()}",
        has_error=False,
        minute=1,
        source_version_key=project_a_key,
    )
    event_a_2 = _runtime_event(
        project_id=project_a.id,
        event_id=f"event-a-2-{uuid4()}",
        has_error=True,
        minute=2,
        source_version_key=project_a_key,
    )
    event_b = _runtime_event(
        project_id=project_b.id,
        event_id=f"event-b-{uuid4()}",
        has_error=True,
        minute=3,
        source_version_key=project_b_key,
    )
    db_session.add_all([event_a_1, event_a_2, event_b])
    await db_session.flush()

    repository = RuntimeEvidenceRepository(db_session)
    project_a_flow = await repository.events_by_project_and_flow_id(
        project_id=project_a.id,
        flow_id="shared-flow",
    )
    project_b_flow = await repository.events_by_project_and_flow_id(
        project_id=project_b.id,
        flow_id="shared-flow",
    )
    project_a_correlation = (
        await repository.events_by_project_and_correlation_id(
            project_id=project_a.id,
            correlation_id="shared-correlation",
        )
    )
    project_a_errors = await repository.error_events_by_project_and_flow_id(
        project_id=project_a.id,
        flow_id="shared-flow",
    )
    project_a_recent = await repository.recent_flows_by_project_id(
        project_id=project_a.id
    )

    assert [event.id for event in project_a_flow] == [event_a_1.id, event_a_2.id]
    assert {event.source_version_key for event in project_a_flow} == {
        project_a_key
    }
    assert [event.id for event in project_b_flow] == [event_b.id]
    assert [event.source_version_key for event in project_b_flow] == [project_b_key]
    assert [event.id for event in project_a_correlation] == [
        event_a_1.id,
        event_a_2.id,
    ]
    assert {event.source_version_key for event in project_a_correlation} == {
        project_a_key
    }
    assert [event.id for event in project_a_errors] == [event_a_2.id]
    assert [event.source_version_key for event in project_a_errors] == [
        project_a_key
    ]
    assert len(project_a_recent) == 1
    assert project_a_recent[0]["flow_id"] == "shared-flow"
    assert project_a_recent[0]["event_count"] == 2
    assert project_a_recent[0]["source_version_key"] == project_a_key
    assert project_b_key not in {
        event.source_version_key
        for event in [
            *project_a_flow,
            *project_a_correlation,
            *project_a_errors,
        ]
    }
