from __future__ import annotations

import pytest

from app.features.flow_diagnostics.rules.errors import evaluate_captured_exception


def _explicit_error(event_id: str) -> dict[str, str]:
    return {
        "event_id": event_id,
        "error_type": "ValueError",
        "error_message": "bad value",
    }


def test_captured_exception_emits_one_finding_for_explicit_error() -> None:
    items = evaluate_captured_exception(errors=[_explicit_error("event-1")])

    assert len(items) == 1
    assert items[0].rule_id == "error.captured_exception"


def test_captured_exception_emits_one_finding_per_explicit_error() -> None:
    items = evaluate_captured_exception(
        errors=[_explicit_error("event-1"), _explicit_error("event-2")]
    )

    assert [item.item_id for item in items] == [
        "error.captured_exception:event-1",
        "error.captured_exception:event-2",
    ]


@pytest.mark.parametrize(
    "error",
    [
        {"event_id": "event-1", "error_message": "bad value"},
        {"event_id": "event-1", "error_type": "ValueError"},
    ],
)
def test_captured_exception_requires_type_and_message(
    error: dict[str, str],
) -> None:
    assert evaluate_captured_exception(errors=[error]) == []


def test_captured_exception_returns_empty_list_for_no_errors() -> None:
    assert evaluate_captured_exception(errors=[]) == []


def test_captured_exception_evidence_references_runtime_event() -> None:
    item = evaluate_captured_exception(errors=[_explicit_error("event-42")])[0]

    assert item.evidence_references[0].evidence_type.value == "runtime_event"
    assert item.evidence_references[0].record_id == "event-42"
