import uuid
from types import SimpleNamespace

import pytest

from app.features.flow_reconstruction.reconstructor import (
    FlowEvidenceNotFoundError,
    FlowReconstructor,
)


PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000123")


class FakeRuntimeEvidenceService:
    def __init__(self, events_by_flow_id: dict[str, list[object] | None]) -> None:
        self.events_by_flow_id = events_by_flow_id
        self.get_events_by_flow_id_calls: list[dict[str, object]] = []

    async def get_events_by_project_and_flow_id(
        self, *, project_id: uuid.UUID, flow_id: str
    ):
        self.get_events_by_flow_id_calls.append(
            {"project_id": project_id, "flow_id": flow_id}
        )
        return self.events_by_flow_id.get(flow_id)


class FakeFlowCaseService:
    def __init__(self, cached_cases=None) -> None:
        self.cached_cases = cached_cases or {}
        self.upsert_case_calls = []
        self.get_case_by_project_and_flow_calls = []
        self.get_cases_by_project_and_flow_ids_calls = []

    async def upsert_case(self, *, project_id: uuid.UUID, flow_id: str, values: dict):
        self.upsert_case_calls.append(
            {
                "project_id": project_id,
                "flow_id": flow_id,
                "values": values,
            }
        )
        return SimpleNamespace(
            project_id=project_id,
            flow_id=flow_id,
            **values,
        )

    async def get_case_by_project_and_flow(
        self, *, project_id: uuid.UUID, flow_id: str
    ):
        self.get_case_by_project_and_flow_calls.append(
            {
                "project_id": project_id,
                "flow_id": flow_id,
            }
        )
        return self.cached_cases.get(flow_id)

    async def get_cases_by_project_and_flow_ids(
        self,
        *,
        project_id: uuid.UUID,
        flow_ids: list[str],
    ):
        self.get_cases_by_project_and_flow_ids_calls.append(
            {
                "project_id": project_id,
                "flow_ids": flow_ids,
            }
        )
        return [
            self.cached_cases[flow_id]
            for flow_id in flow_ids
            if flow_id in self.cached_cases
        ]


class FakeBuilder:
    def __init__(self) -> None:
        self.build_case_values_calls = []

    def build_case_values(
        self, *, project_id: uuid.UUID, flow_id: str, events: list[object]
    ):
        self.build_case_values_calls.append(
            {
                "project_id": project_id,
                "flow_id": flow_id,
                "events": events,
            }
        )
        return {
            "terminal_state": "completed",
            "evidence_hash": f"hash-{flow_id}",
            "evidence_event_count": len(events),
        }


def make_reconstructor(
    *,
    events_by_flow_id=None,
    cached_cases=None,
):
    runtime_evidence_service = FakeRuntimeEvidenceService(events_by_flow_id or {})
    flow_case_service = FakeFlowCaseService(cached_cases=cached_cases)
    builder = FakeBuilder()
    reconstructor = FlowReconstructor(
        runtime_evidence_service=runtime_evidence_service,
        flow_case_service=flow_case_service,
        builder=builder,
    )
    return reconstructor, runtime_evidence_service, flow_case_service, builder


def make_case(flow_id: str):
    return SimpleNamespace(
        project_id=PROJECT_ID,
        flow_id=flow_id,
        terminal_state="completed",
        evidence_hash=f"cached-{flow_id}",
    )


@pytest.mark.asyncio
async def test_reconstruct_flow_builds_case_values_and_upserts_case():
    events = [object(), object()]
    reconstructor, runtime_service, flow_case_service, builder = make_reconstructor(
        events_by_flow_id={"flow_123": events},
    )

    result = await reconstructor.reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow_123",
    )

    assert result.project_id == PROJECT_ID
    assert result.flow_id == "flow_123"
    assert result.terminal_state == "completed"
    assert result.evidence_hash == "hash-flow_123"
    assert runtime_service.get_events_by_flow_id_calls == [
        {"project_id": PROJECT_ID, "flow_id": "flow_123"}
    ]
    assert builder.build_case_values_calls == [
        {
            "project_id": PROJECT_ID,
            "flow_id": "flow_123",
            "events": events,
        }
    ]
    assert flow_case_service.upsert_case_calls == [
        {
            "project_id": PROJECT_ID,
            "flow_id": "flow_123",
            "values": {
                "terminal_state": "completed",
                "evidence_hash": "hash-flow_123",
                "evidence_event_count": 2,
            },
        }
    ]


@pytest.mark.asyncio
async def test_reconstruct_flow_raises_when_runtime_evidence_is_missing():
    reconstructor, runtime_service, flow_case_service, builder = make_reconstructor(
        events_by_flow_id={"flow_123": []},
    )

    with pytest.raises(
        FlowEvidenceNotFoundError,
        match="No runtime events found for flow_id=flow_123",
    ):
        await reconstructor.reconstruct_flow(
            project_id=PROJECT_ID,
            flow_id="flow_123",
        )

    assert runtime_service.get_events_by_flow_id_calls == [
        {"project_id": PROJECT_ID, "flow_id": "flow_123"}
    ]
    assert builder.build_case_values_calls == []
    assert flow_case_service.upsert_case_calls == []


@pytest.mark.asyncio
async def test_reconstruct_many_flows_reconstructs_sequentially():
    reconstructor, runtime_service, flow_case_service, builder = make_reconstructor(
        events_by_flow_id={
            "flow_1": ["event_1"],
            "flow_2": ["event_2"],
        },
    )

    results = await reconstructor.reconstruct_many_flows(
        project_id=PROJECT_ID,
        flow_ids=["flow_1", "flow_2"],
    )

    assert [case.flow_id for case in results] == ["flow_1", "flow_2"]
    assert runtime_service.get_events_by_flow_id_calls == [
        {"project_id": PROJECT_ID, "flow_id": "flow_1"},
        {"project_id": PROJECT_ID, "flow_id": "flow_2"},
    ]
    assert [call["flow_id"] for call in builder.build_case_values_calls] == [
        "flow_1",
        "flow_2",
    ]
    assert [call["flow_id"] for call in flow_case_service.upsert_case_calls] == [
        "flow_1",
        "flow_2",
    ]


@pytest.mark.asyncio
async def test_get_or_reconstruct_flow_returns_cached_case_without_reconstructing():
    cached_case = make_case("flow_123")
    reconstructor, runtime_service, flow_case_service, builder = make_reconstructor(
        cached_cases={"flow_123": cached_case},
    )

    result = await reconstructor.get_or_reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow_123",
    )

    assert result == cached_case
    assert flow_case_service.get_case_by_project_and_flow_calls == [
        {
            "project_id": PROJECT_ID,
            "flow_id": "flow_123",
        }
    ]
    assert runtime_service.get_events_by_flow_id_calls == []
    assert builder.build_case_values_calls == []
    assert flow_case_service.upsert_case_calls == []


@pytest.mark.asyncio
async def test_get_or_reconstruct_flow_reconstructs_when_cache_misses():
    reconstructor, runtime_service, flow_case_service, builder = make_reconstructor(
        events_by_flow_id={"flow_123": ["event_1"]},
    )

    result = await reconstructor.get_or_reconstruct_flow(
        project_id=PROJECT_ID,
        flow_id="flow_123",
    )

    assert result.flow_id == "flow_123"
    assert flow_case_service.get_case_by_project_and_flow_calls == [
        {
            "project_id": PROJECT_ID,
            "flow_id": "flow_123",
        }
    ]
    assert runtime_service.get_events_by_flow_id_calls == [
        {"project_id": PROJECT_ID, "flow_id": "flow_123"}
    ]
    assert [call["flow_id"] for call in builder.build_case_values_calls] == [
        "flow_123"
    ]
    assert [call["flow_id"] for call in flow_case_service.upsert_case_calls] == [
        "flow_123"
    ]


@pytest.mark.asyncio
async def test_get_or_reconstruct_many_flows_reconstructs_missing_and_preserves_order():
    cached_flow_2 = make_case("flow_2")
    reconstructor, runtime_service, flow_case_service, builder = make_reconstructor(
        cached_cases={"flow_2": cached_flow_2},
        events_by_flow_id={
            "flow_1": ["event_1"],
            "flow_3": ["event_3"],
        },
    )

    results = await reconstructor.get_or_reconstruct_many_flows(
        project_id=PROJECT_ID,
        flow_ids=["flow_1", "flow_2", "flow_3"],
    )

    assert [case.flow_id for case in results] == ["flow_1", "flow_2", "flow_3"]
    assert results[1] == cached_flow_2
    assert flow_case_service.get_cases_by_project_and_flow_ids_calls == [
        {
            "project_id": PROJECT_ID,
            "flow_ids": ["flow_1", "flow_2", "flow_3"],
        }
    ]
    assert runtime_service.get_events_by_flow_id_calls == [
        {"project_id": PROJECT_ID, "flow_id": "flow_1"},
        {"project_id": PROJECT_ID, "flow_id": "flow_3"},
    ]
    assert [call["flow_id"] for call in builder.build_case_values_calls] == [
        "flow_1",
        "flow_3",
    ]
    assert [call["flow_id"] for call in flow_case_service.upsert_case_calls] == [
        "flow_1",
        "flow_3",
    ]
