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

    rows = await RuntimeEvidenceRepository.get_recent_flows(db=db, limit=10)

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
        await RuntimeEvidenceRepository.events_by_corr_id(
            db=FailingDbSession(),
            correlation_id="corr-1",
        )

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)


@pytest.mark.asyncio
async def test_recent_flows_wraps_database_errors() -> None:
    with pytest.raises(RuntimeError, match="Failed to fetch recent runtime flows"):
        await RuntimeEvidenceRepository.get_recent_flows(db=FailingDbSession())
