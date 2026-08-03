import uuid
from dataclasses import dataclass
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, call

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.source_linking.coordinator import SourceLinkingCoordinator
from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import SourceLinkRepository
from app.features.source_linking.service import SourceLinkingService

PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000201")
SOURCE_VERSION_KEY = uuid.UUID("00000000-0000-0000-0000-000000000202")


def make_source_link(*, flow_id: str) -> SourceLink:
    return cast(
        SourceLink,
        SimpleNamespace(
            project_id=PROJECT_ID,
            reconstructed_flow_case=SimpleNamespace(flow_id=flow_id),
        ),
    )


@dataclass
class CoordinatorHarness:
    coordinator: SourceLinkingCoordinator
    db: AsyncMock
    link: AsyncMock
    list_waiting: AsyncMock


def make_coordinator(
    *,
    waiting_links: list[SourceLink] | None = None,
    linked_results: list[SourceLink] | None = None,
) -> CoordinatorHarness:
    db = AsyncMock(spec=AsyncSession)
    link = AsyncMock(side_effect=linked_results)
    list_waiting = AsyncMock(return_value=waiting_links or [])
    service = cast(
        SourceLinkingService,
        SimpleNamespace(link_reconstructed_flow_case=link),
    )
    repository = cast(
        SourceLinkRepository,
        SimpleNamespace(
            list_waiting_by_project_and_source_version_key=list_waiting,
        ),
    )
    return CoordinatorHarness(
        coordinator=SourceLinkingCoordinator(
            db=db,
            source_linking_service=service,
            source_link_repository=repository,
        ),
        db=db,
        link=link,
        list_waiting=list_waiting,
    )


@pytest.mark.asyncio
async def test_handle_reconstructed_case_ready_returns_exact_service_result() -> None:
    expected = make_source_link(flow_id="flow-1")
    harness = make_coordinator(linked_results=[expected])

    result = await harness.coordinator.handle_reconstructed_case_ready(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )

    assert result is expected
    harness.link.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.db.commit.assert_awaited_once_with()
    harness.db.rollback.assert_not_awaited()
    harness.list_waiting.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_reconstructed_case_ready_rolls_back_on_service_failure() -> None:
    expected_error = RuntimeError("link failed")
    harness = make_coordinator()
    harness.link.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await harness.coordinator.handle_reconstructed_case_ready(
            project_id=PROJECT_ID,
            flow_id="flow-1",
        )

    assert exc_info.value is expected_error
    harness.link.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.db.rollback.assert_awaited_once_with()
    harness.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_source_snapshot_ready_relinks_every_waiting_case_in_order() -> (
    None
):
    waiting_links = [
        make_source_link(flow_id="flow-1"),
        make_source_link(flow_id="flow-2"),
        make_source_link(flow_id="flow-3"),
    ]
    linked_results = [
        make_source_link(flow_id="updated-flow-1"),
        make_source_link(flow_id="updated-flow-2"),
        make_source_link(flow_id="updated-flow-3"),
    ]
    harness = make_coordinator(
        waiting_links=waiting_links,
        linked_results=linked_results,
    )

    result = await harness.coordinator.handle_source_snapshot_ready(
        project_id=PROJECT_ID,
        source_version_key=SOURCE_VERSION_KEY,
    )

    assert result == linked_results
    assert all(actual is expected for actual, expected in zip(result, linked_results))
    harness.list_waiting.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=SOURCE_VERSION_KEY,
    )
    assert harness.link.await_args_list == [
        call(project_id=PROJECT_ID, flow_id="flow-1"),
        call(project_id=PROJECT_ID, flow_id="flow-2"),
        call(project_id=PROJECT_ID, flow_id="flow-3"),
    ]
    harness.db.commit.assert_awaited_once_with()
    harness.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_source_snapshot_ready_returns_empty_when_no_links_are_waiting() -> (
    None
):
    harness = make_coordinator()

    result = await harness.coordinator.handle_source_snapshot_ready(
        project_id=PROJECT_ID,
        source_version_key=SOURCE_VERSION_KEY,
    )

    assert result == []
    harness.list_waiting.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=SOURCE_VERSION_KEY,
    )
    harness.link.assert_not_awaited()
    harness.db.commit.assert_awaited_once_with()
    harness.db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_source_snapshot_ready_rolls_back_on_repository_failure() -> None:
    expected_error = RuntimeError("waiting-link query failed")
    harness = make_coordinator()
    harness.list_waiting.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await harness.coordinator.handle_source_snapshot_ready(
            project_id=PROJECT_ID,
            source_version_key=SOURCE_VERSION_KEY,
        )

    assert exc_info.value is expected_error
    harness.list_waiting.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=SOURCE_VERSION_KEY,
    )
    harness.link.assert_not_awaited()
    harness.db.rollback.assert_awaited_once_with()
    harness.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_source_snapshot_ready_propagates_linking_service_error() -> None:
    class ExpectedLinkingError(RuntimeError):
        pass

    waiting_links = [
        make_source_link(flow_id="flow-1"),
        make_source_link(flow_id="flow-2"),
        make_source_link(flow_id="flow-3"),
    ]
    first_result = make_source_link(flow_id="updated-flow-1")
    expected_error = ExpectedLinkingError("link failed")
    harness = make_coordinator(waiting_links=waiting_links)
    harness.link.side_effect = [first_result, expected_error]

    with pytest.raises(ExpectedLinkingError) as exc_info:
        await harness.coordinator.handle_source_snapshot_ready(
            project_id=PROJECT_ID,
            source_version_key=SOURCE_VERSION_KEY,
        )

    assert exc_info.value is expected_error
    harness.list_waiting.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=SOURCE_VERSION_KEY,
    )
    assert harness.link.await_args_list == [
        call(project_id=PROJECT_ID, flow_id="flow-1"),
        call(project_id=PROJECT_ID, flow_id="flow-2"),
    ]
    harness.db.rollback.assert_awaited_once_with()
    harness.db.commit.assert_not_awaited()
