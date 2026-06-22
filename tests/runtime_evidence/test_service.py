from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.features.runtime_evidence.service import RuntimeEvidenceService


@pytest.mark.asyncio
async def test_service_awaits_and_delegates_runtime_evidence_queries() -> None:
    db = object()
    repo = SimpleNamespace(
        events_by_flow_id=AsyncMock(return_value=["flow-event"]),
        events_by_corr_id=AsyncMock(return_value=["correlation-event"]),
        get_recent_flows=AsyncMock(return_value=["recent-flow"]),
        get_error_events_by_flow_id=AsyncMock(return_value=["error-event"]),
    )
    service = RuntimeEvidenceService(db)
    service.repository = repo

    assert await service.get_events_by_flow_id(flow_id="flow-1") == [
        "flow-event"
    ]
    assert await service.get_events_by_correlation_id(
        correlation_id="corr-1",
    ) == ["correlation-event"]
    assert await service.get_recent_flows() == ["recent-flow"]
    assert await service.get_error_events_by_flow_id(flow_id="flow-1") == [
        "error-event"
    ]

    repo.events_by_flow_id.assert_awaited_once_with(flow_id="flow-1")
    repo.events_by_corr_id.assert_awaited_once_with(correlation_id="corr-1")
    repo.get_recent_flows.assert_awaited_once_with()
    repo.get_error_events_by_flow_id.assert_awaited_once_with(
        flow_id="flow-1",
    )
