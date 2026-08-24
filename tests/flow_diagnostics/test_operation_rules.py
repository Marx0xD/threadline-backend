from __future__ import annotations

from app.features.flow_diagnostics.enums import DiagnosticSeverity
from app.features.flow_diagnostics.rules.operations import evaluate_failed_operation


def _terminal(event_id: str, phase: str) -> dict[str, object]:
    return {
        "event_id": event_id,
        "event_phase": phase,
        "is_terminal": True,
    }


def test_failed_operation_emits_error_for_latest_failed_terminal_event() -> None:
    item = evaluate_failed_operation(
        operation={"operation_id": "operation-1", "event_ids": ["event-1"]},
        timeline=[_terminal("event-1", "failed")],
    )

    assert item is not None
    assert item.rule_id == "operation.failed"
    assert item.severity is DiagnosticSeverity.ERROR


def test_failed_operation_uses_latest_terminal_event() -> None:
    item = evaluate_failed_operation(
        operation={
            "operation_id": "operation-1",
            "event_ids": ["failed-event", "completed-event"],
        },
        timeline=[
            _terminal("failed-event", "failed"),
            _terminal("completed-event", "completed"),
        ],
    )

    assert item is None


def test_failed_operation_preserves_timeline_order_not_event_id_order() -> None:
    item = evaluate_failed_operation(
        operation={
            "operation_id": "operation-1",
            "event_ids": ["failed-event", "completed-event"],
        },
        timeline=[
            _terminal("completed-event", "completed"),
            _terminal("failed-event", "failed"),
        ],
    )

    assert item is not None
    assert item.evidence_references[1].record_id == "failed-event"


def test_failed_operation_does_not_use_unreferenced_timeline_events() -> None:
    item = evaluate_failed_operation(
        operation={
            "operation_id": "operation-1",
            "event_ids": ["completed-event"],
        },
        timeline=[
            _terminal("completed-event", "completed"),
            _terminal("unreferenced-failure", "failed"),
        ],
    )

    assert item is None


def test_failed_operation_does_not_trigger_for_completed_terminal() -> None:
    assert evaluate_failed_operation(
        operation={"operation_id": "operation-1", "event_ids": ["event-1"]},
        timeline=[_terminal("event-1", "completed")],
    ) is None


def test_failed_operation_does_not_trigger_for_dropped_terminal() -> None:
    assert evaluate_failed_operation(
        operation={"operation_id": "operation-1", "event_ids": ["event-1"]},
        timeline=[_terminal("event-1", "dropped")],
    ) is None


def test_failed_operation_does_not_trigger_without_terminal_event() -> None:
    assert evaluate_failed_operation(
        operation={"operation_id": "operation-1", "event_ids": ["event-1"]},
        timeline=[
            {
                "event_id": "event-1",
                "event_phase": "started",
                "is_terminal": False,
            }
        ],
    ) is None


def test_failed_operation_requires_operation_id() -> None:
    assert evaluate_failed_operation(
        operation={"event_ids": ["event-1"]},
        timeline=[_terminal("event-1", "failed")],
    ) is None


def test_failed_operation_evidence_references_operation_and_terminal_event() -> None:
    item = evaluate_failed_operation(
        operation={"operation_id": "operation-1", "event_ids": ["event-1"]},
        timeline=[_terminal("event-1", "failed")],
    )

    assert item is not None
    assert [reference.evidence_type.value for reference in item.evidence_references] == [
        "operation",
        "runtime_event",
    ]
    assert [reference.record_id for reference in item.evidence_references] == [
        "operation-1",
        "event-1",
    ]
