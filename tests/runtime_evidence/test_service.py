from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.features.runtime_evidence.service import RunTImeEvidenceQueryService


@pytest.mark.asyncio
async def test_service_awaits_and_delegates_runtime_evidence_queries() -> None:
    db = object()
    repo = SimpleNamespace(
        events_by_flow_id=AsyncMock(return_value=["flow-event"]),
        events_by_corr_id=AsyncMock(return_value=["correlation-event"]),
        get_recent_flows=AsyncMock(return_value=["recent-flow"]),
        get_error_events_by_flow_id=AsyncMock(return_value=["error-event"]),
    )
    service = RunTImeEvidenceQueryService()
    service.runtime_evidence_repo = repo

    assert await service.get_events_by_flow_id(db=db, flow_id="flow-1") == [
        "flow-event"
    ]
    assert await service.get_events_by_correlation_id(
        db=db,
        correlation_id="corr-1",
    ) == ["correlation-event"]
    assert await service.get_recent_flows(db=db) == ["recent-flow"]
    assert await service.get_error_events_by_flow_id(db=db, flow_id="flow-1") == [
        "error-event"
    ]

    repo.events_by_flow_id.assert_awaited_once_with(flow_id="flow-1", db=db)
    repo.events_by_corr_id.assert_awaited_once_with(correlation_id="corr-1", db=db)
    repo.get_recent_flows.assert_awaited_once_with(db=db)
    repo.get_error_events_by_flow_id.assert_awaited_once_with(
        db=db,
        flow_id="flow-1",
    )
