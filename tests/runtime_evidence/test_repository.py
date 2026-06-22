from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.features.runtime_evidence.repository import RuntimeEvidenceRepository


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

    if method_name == "events_by_corr_id":
        await method(correlation_id="corr-1")
    else:
        await method(flow_id="flow-1")

    return db.statement


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method_name",
    [
        "events_by_flow_id",
        "events_by_corr_id",
        "get_error_events_by_flow_id",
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
    started_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    last_event_at = datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc)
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

    rows = await repository.get_recent_flows(limit=10)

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
        await repository.events_by_corr_id(
            correlation_id="corr-1",
        )

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)


@pytest.mark.asyncio
async def test_recent_flows_wraps_database_errors() -> None:
    with pytest.raises(RuntimeError, match="Failed to fetch recent runtime flows"):
        repository = RuntimeEvidenceRepository(FailingDbSession())
        await repository.get_recent_flows()
