from __future__ import annotations

import pytest

from app.features.flow_diagnostics.enums import DiagnosticSeverity
from app.features.flow_diagnostics.rules.flows import evaluate_incomplete_flow


def test_incomplete_flow_emits_warning_for_incomplete_state() -> None:
    item = evaluate_incomplete_flow(
        reconstructed_flow_case_id="case-1",
        terminal_state="incomplete",
    )

    assert item is not None
    assert item.rule_id == "flow.incomplete"
    assert item.severity is DiagnosticSeverity.WARNING


@pytest.mark.parametrize("terminal_state", ["completed", "failed", "unknown"])
def test_incomplete_flow_does_not_trigger_for_other_states(
    terminal_state: str,
) -> None:
    assert evaluate_incomplete_flow(
        reconstructed_flow_case_id="case-1",
        terminal_state=terminal_state,
    ) is None


def test_incomplete_flow_evidence_references_reconstructed_case() -> None:
    item = evaluate_incomplete_flow(
        reconstructed_flow_case_id="case-42",
        terminal_state="incomplete",
    )

    assert item is not None
    assert item.evidence_references[0].evidence_type.value == "reconstructed_case"
    assert item.evidence_references[0].record_id == "case-42"
