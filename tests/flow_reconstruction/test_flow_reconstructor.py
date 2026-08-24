import uuid
from dataclasses import dataclass
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, Mock, call

import pytest

from app.features.flow_reconstruction.builder import FlowCaseBuilder
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.flow_reconstruction.reconstructor import (
    FlowEvidenceNotFoundError,
    FlowReconstructor,
)
from app.features.flow_reconstruction.service import FlowReconstructionService
from app.features.flow_diagnostics.service import FlowDiagnosticService
from app.features.runtime_evidence.service import RuntimeEvidenceService
from app.features.source_linking.coordinator import SourceLinkingCoordinator

PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000123")


def make_case(flow_id: str) -> ReconstructedFlowCase:
    return cast(
        ReconstructedFlowCase,
        SimpleNamespace(
            project_id=PROJECT_ID,
            flow_id=flow_id,
            terminal_state="completed",
            evidence_hash=f"hash-{flow_id}",
        ),
    )


@dataclass
class ReconstructorHarness:
    reconstructor: FlowReconstructor
    get_events: AsyncMock
    upsert_case: AsyncMock
    get_case: AsyncMock
    get_cases: AsyncMock
    builder: Mock
    coordinate: AsyncMock
    diagnose: AsyncMock


def make_reconstructor(
    *,
    events: list[object] | None = None,
    upsert_result: ReconstructedFlowCase | None = None,
    cached_case: ReconstructedFlowCase | None = None,
    cached_cases: list[ReconstructedFlowCase] | None = None,
    case_values: dict[str, object] | None = None,
) -> ReconstructorHarness:
    get_events = AsyncMock(return_value=events if events is not None else [object()])
    upsert_case = AsyncMock(return_value=upsert_result)
    get_case = AsyncMock(return_value=cached_case)
    get_cases = AsyncMock(return_value=cached_cases or [])
    runtime_evidence_service = cast(
        RuntimeEvidenceService,
        SimpleNamespace(get_events_by_project_and_flow_id=get_events),
    )
    flow_case_service = cast(
        FlowReconstructionService,
        SimpleNamespace(
            upsert_case=upsert_case,
            get_case_by_project_and_flow=get_case,
            get_cases_by_project_and_flow_ids=get_cases,
        ),
    )
    builder = Mock(spec=FlowCaseBuilder)
    builder.build_case_values.return_value = case_values or {
        "terminal_state": "completed",
        "evidence_hash": "hash-flow-1",
        "evidence_event_count": 1,
    }
    coordinate = AsyncMock()
    coordinator = cast(
        SourceLinkingCoordinator,
        SimpleNamespace(handle_reconstructed_case_ready=coordinate),
    )
    diagnose = AsyncMock()
    diagnostic_service = cast(
        FlowDiagnosticService,
        SimpleNamespace(diagnose_flow=diagnose),
    )
    return ReconstructorHarness(
        reconstructor=FlowReconstructor(
            runtime_evidence_service=runtime_evidence_service,
            flow_case_service=flow_case_service,
            builder=builder,
            source_linking_coordinator=coordinator,
            flow_diagnostic_service=diagnostic_service,
        ),
        get_events=get_events,
        upsert_case=upsert_case,
        get_case=get_case,
        get_cases=get_cases,
        builder=builder,
        coordinate=coordinate,
        diagnose=diagnose,
    )


@pytest.mark.asyncio
async def test_reconstruct_flow_persists_coordinates_and_returns_exact_case() -> None:
    events = [object(), object()]
    case_values = {
        "terminal_state": "completed",
        "evidence_hash": "hash-flow-1",
        "evidence_event_count": 2,
    }
    reconstructed_case = make_case("flow-1")
    harness = make_reconstructor(
        events=events,
        upsert_result=reconstructed_case,
        case_values=case_values,
    )

    result = await harness.reconstructor.reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )

    assert result is reconstructed_case
    harness.get_events.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.builder.build_case_values.assert_called_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        events=events,
    )
    harness.upsert_case.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        values=case_values,
    )
    harness.coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.diagnose.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )


@pytest.mark.asyncio
async def test_reconstruct_flow_coordinates_after_persistence() -> None:
    call_order: list[str] = []
    reconstructed_case = make_case("flow-1")
    harness = make_reconstructor(upsert_result=reconstructed_case)

    async def persist_case(**_kwargs: object) -> ReconstructedFlowCase:
        call_order.append("upsert_case")
        return reconstructed_case

    async def coordinate_case(**_kwargs: object) -> None:
        call_order.append("handle_reconstructed_case_ready")

    async def diagnose_flow(**_kwargs: object) -> None:
        call_order.append("diagnose_flow")

    harness.upsert_case.side_effect = persist_case
    harness.coordinate.side_effect = coordinate_case
    harness.diagnose.side_effect = diagnose_flow

    await harness.reconstructor.reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )

    assert call_order == [
        "upsert_case",
        "handle_reconstructed_case_ready",
        "diagnose_flow",
    ]


@pytest.mark.asyncio
async def test_reconstruct_flow_raises_when_runtime_evidence_is_missing() -> None:
    harness = make_reconstructor(events=[])

    with pytest.raises(
        FlowEvidenceNotFoundError,
        match="No runtime events found for flow_id=flow-1",
    ):
        await harness.reconstructor.reconstruct_flow(
            project_id=PROJECT_ID,
            flow_id="flow-1",
        )

    harness.get_events.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.builder.build_case_values.assert_not_called()
    harness.upsert_case.assert_not_awaited()
    harness.coordinate.assert_not_awaited()
    harness.diagnose.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconstruct_flow_propagates_coordinator_failure_after_persistence() -> (
    None
):
    reconstructed_case = make_case("flow-1")
    expected_error = RuntimeError("source linking failed")
    harness = make_reconstructor(upsert_result=reconstructed_case)
    harness.coordinate.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await harness.reconstructor.reconstruct_flow(
            project_id=PROJECT_ID,
            flow_id="flow-1",
        )

    assert exc_info.value is expected_error
    harness.upsert_case.assert_awaited_once()
    harness.coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.diagnose.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconstruct_flow_does_not_diagnose_when_persistence_fails() -> None:
    expected_error = RuntimeError("reconstruction persistence failed")
    harness = make_reconstructor()
    harness.upsert_case.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await harness.reconstructor.reconstruct_flow(
            project_id=PROJECT_ID,
            flow_id="flow-1",
        )

    assert exc_info.value is expected_error
    harness.coordinate.assert_not_awaited()
    harness.diagnose.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconstruct_many_flows_reconstructs_and_coordinates_each_flow_in_order() -> (
    None
):
    flow_ids = ["flow-1", "flow-2", "flow-3"]
    reconstructed_cases = {flow_id: make_case(flow_id) for flow_id in flow_ids}
    harness = make_reconstructor()

    async def get_events(*, project_id: uuid.UUID, flow_id: str) -> list[str]:
        assert project_id == PROJECT_ID
        return [f"event-{flow_id}"]

    async def upsert_case(
        *, project_id: uuid.UUID, flow_id: str, values: dict[str, object]
    ) -> ReconstructedFlowCase:
        assert project_id == PROJECT_ID
        assert values == {"evidence_hash": f"hash-{flow_id}"}
        return reconstructed_cases[flow_id]

    harness.get_events.side_effect = get_events
    harness.builder.build_case_values.side_effect = (
        lambda *, project_id, flow_id, events: {"evidence_hash": f"hash-{flow_id}"}
    )
    harness.upsert_case.side_effect = upsert_case

    result = await harness.reconstructor.reconstruct_many_flows(
        project_id=PROJECT_ID,
        flow_ids=flow_ids,
    )

    assert result == [reconstructed_cases[flow_id] for flow_id in flow_ids]
    assert all(
        actual is reconstructed_cases[flow_id]
        for actual, flow_id in zip(result, flow_ids)
    )
    assert harness.get_events.await_args_list == [
        call(project_id=PROJECT_ID, flow_id=flow_id) for flow_id in flow_ids
    ]
    assert harness.upsert_case.await_count == len(flow_ids)
    assert harness.coordinate.await_args_list == [
        call(project_id=PROJECT_ID, flow_id=flow_id) for flow_id in flow_ids
    ]
    assert harness.diagnose.await_args_list == [
        call(project_id=PROJECT_ID, flow_id=flow_id) for flow_id in flow_ids
    ]


@pytest.mark.asyncio
async def test_get_or_reconstruct_flow_coordinates_and_returns_cached_case() -> None:
    cached_case = make_case("flow-1")
    harness = make_reconstructor(cached_case=cached_case)

    result = await harness.reconstructor.get_or_reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )

    assert result is cached_case
    harness.get_case.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.get_events.assert_not_awaited()
    harness.upsert_case.assert_not_awaited()
    harness.diagnose.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )


@pytest.mark.asyncio
async def test_get_or_reconstruct_flow_coordinates_missing_case_exactly_once() -> None:
    reconstructed_case = make_case("flow-1")
    harness = make_reconstructor(upsert_result=reconstructed_case)

    result = await harness.reconstructor.get_or_reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )

    assert result is reconstructed_case
    harness.get_case.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.get_events.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.upsert_case.assert_awaited_once()
    harness.coordinate.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    harness.diagnose.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )


@pytest.mark.asyncio
async def test_get_or_reconstruct_many_coordinates_cached_and_missing_once_in_order() -> (
    None
):
    flow_ids = ["flow-1", "flow-2", "flow-3", "flow-4"]
    cached_cases = [make_case("flow-2"), make_case("flow-4")]
    reconstructed_cases = {
        "flow-1": make_case("flow-1"),
        "flow-3": make_case("flow-3"),
    }
    harness = make_reconstructor(cached_cases=cached_cases)

    async def get_events(*, project_id: uuid.UUID, flow_id: str) -> list[str]:
        assert project_id == PROJECT_ID
        return [f"event-{flow_id}"]

    async def upsert_case(
        *, project_id: uuid.UUID, flow_id: str, values: dict[str, object]
    ) -> ReconstructedFlowCase:
        assert project_id == PROJECT_ID
        return reconstructed_cases[flow_id]

    harness.get_events.side_effect = get_events
    harness.upsert_case.side_effect = upsert_case

    result = await harness.reconstructor.get_or_reconstruct_many_flows(
        project_id=PROJECT_ID,
        flow_ids=flow_ids,
    )

    expected_cases = [
        reconstructed_cases["flow-1"],
        cached_cases[0],
        reconstructed_cases["flow-3"],
        cached_cases[1],
    ]
    assert result == expected_cases
    assert all(actual is expected for actual, expected in zip(result, expected_cases))
    harness.get_cases.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_ids=flow_ids,
    )
    assert harness.get_events.await_args_list == [
        call(project_id=PROJECT_ID, flow_id="flow-1"),
        call(project_id=PROJECT_ID, flow_id="flow-3"),
    ]
    assert harness.upsert_case.await_count == 2
    assert harness.coordinate.await_args_list == [
        call(project_id=PROJECT_ID, flow_id="flow-2"),
        call(project_id=PROJECT_ID, flow_id="flow-4"),
        call(project_id=PROJECT_ID, flow_id="flow-1"),
        call(project_id=PROJECT_ID, flow_id="flow-3"),
    ]
    assert harness.diagnose.await_args_list == [
        call(project_id=PROJECT_ID, flow_id="flow-2"),
        call(project_id=PROJECT_ID, flow_id="flow-4"),
        call(project_id=PROJECT_ID, flow_id="flow-1"),
        call(project_id=PROJECT_ID, flow_id="flow-3"),
    ]


@pytest.mark.asyncio
async def test_get_or_reconstruct_flow_propagates_coordinator_failure_for_cached_case() -> (
    None
):
    cached_case = make_case("flow-1")
    expected_error = RuntimeError("source linking failed")
    harness = make_reconstructor(cached_case=cached_case)
    harness.coordinate.side_effect = expected_error

    with pytest.raises(RuntimeError) as exc_info:
        await harness.reconstructor.get_or_reconstruct_flow(
            project_id=PROJECT_ID,
            flow_id="flow-1",
        )

    assert exc_info.value is expected_error
    harness.get_events.assert_not_awaited()
    harness.upsert_case.assert_not_awaited()
