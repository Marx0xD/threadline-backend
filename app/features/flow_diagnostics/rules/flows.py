from __future__ import annotations

from app.features.flow_diagnostics.enums import (
    DiagnosticEvidenceType,
    DiagnosticItemKind,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.schemas import (
    DiagnosticEvidenceReference,
    FlowDiagnosticItem,
)


def evaluate_incomplete_flow(
    *,
    reconstructed_flow_case_id: str,
    terminal_state: str,
) -> FlowDiagnosticItem | None:
    """
    Evaluate flow.incomplete.

    Trigger when:
    - terminal_state == "incomplete"

    This means the reconstructed evidence contains no terminal event.


    """
    if  terminal_state != "incomplete":
        return None
    return FlowDiagnosticItem(
        item_id=f"flow.incomplete:{reconstructed_flow_case_id}",
        kind=DiagnosticItemKind.FINDING,
        rule_id="flow.incomplete",
        rule_version=1,
        severity=DiagnosticSeverity.WARNING,
        title="Flow reconstruction is incomplete",
        description=(
            "The reconstructed flow case is incomplete. "
            "This means the reconstructed evidence contains no terminal event."
        ),
        evidence_references=[
            DiagnosticEvidenceReference(
                evidence_type=DiagnosticEvidenceType.RECONSTRUCTED_CASE,
                record_id=reconstructed_flow_case_id,
            )
        ],
    )