from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.features.runtime_evidence.service import RuntimeEvidenceService


@pytest.mark.asyncio
async def test_service_delegates_only_project_scoped_runtime_evidence_queries() -> None:
    project_id = uuid4()
    repo = SimpleNamespace(
        events_by_project_and_flow_id=AsyncMock(return_value=["flow-event"]),
        events_by_project_and_correlation_id=AsyncMock(
            return_value=["correlation-event"]
        ),
        recent_flows_by_project_id=AsyncMock(return_value=["recent-flow"]),
        error_events_by_project_and_flow_id=AsyncMock(return_value=["error-event"]),
    )
    service = RuntimeEvidenceService(object())
    service.repository = repo

    assert await service.get_events_by_project_and_flow_id(
        project_id=project_id,
        flow_id="flow-1",
    ) == ["flow-event"]
    assert await service.get_events_by_project_and_correlation_id(
        project_id=project_id,
        correlation_id="corr-1",
    ) == ["correlation-event"]
    assert await service.get_recent_flows_by_project_id(
        project_id=project_id
    ) == ["recent-flow"]
    assert await service.get_error_events_by_project_and_flow_id(
        project_id=project_id,
        flow_id="flow-1",
    ) == ["error-event"]

    repo.events_by_project_and_flow_id.assert_awaited_once_with(
        project_id=project_id,
        flow_id="flow-1",
    )
    repo.events_by_project_and_correlation_id.assert_awaited_once_with(
        project_id=project_id,
        correlation_id="corr-1",
    )
    repo.recent_flows_by_project_id.assert_awaited_once_with(project_id=project_id)
    repo.error_events_by_project_and_flow_id.assert_awaited_once_with(
        project_id=project_id,
        flow_id="flow-1",
    )


def test_service_exposes_no_unscoped_public_query_methods() -> None:
    assert not hasattr(RuntimeEvidenceService, "get_events_by_flow_id")
    assert not hasattr(RuntimeEvidenceService, "get_events_by_correlation_id")
    assert not hasattr(RuntimeEvidenceService, "get_recent_flows")
    assert not hasattr(RuntimeEvidenceService, "get_error_events_by_flow_id")
