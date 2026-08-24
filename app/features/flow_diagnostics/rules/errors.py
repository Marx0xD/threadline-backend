from __future__ import annotations

from typing import Any

from app.features.flow_diagnostics.enums import (
    DiagnosticEvidenceType,
    DiagnosticItemKind,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.schemas import (
    DiagnosticEvidenceReference,
    FlowDiagnosticItem,
)


def evaluate_captured_exception(
    *,
    errors: list[dict[str, Any]],
) -> list[FlowDiagnosticItem]:
    """
    Evaluate error.captured_exception.

    Emit one finding for each reconstructed error entry that contains
    explicit error_type and error_message values.

    Do not trigger from has_error alone.
    Do not classify the exception as handled or unhandled.
    """
    diagnostics: list[FlowDiagnosticItem] = []

    for error in errors:
        if not _is_explicit_error(error=error):
            continue

        event_id = error.get("event_id")
        error_type = error.get("error_type")
        error_message = error.get("error_message")

        if event_id is None:
            continue

        diagnostics.append(
            FlowDiagnosticItem(
                item_id=f"error.captured_exception:{event_id}",
                kind=DiagnosticItemKind.FINDING,
                rule_id="error.captured_exception",
                rule_version=1,
                severity=DiagnosticSeverity.WARNING,
                title="Exception captured",
                description=(
                    f"The runtime event captured {error_type}: {error_message}."
                ),
                evidence_references=[
                    DiagnosticEvidenceReference(
                        evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                        record_id=event_id,
                    )
                ],
            )
        )

    return diagnostics
def _is_explicit_error(
    *,
    error: dict[str, Any],
) -> bool:
    return bool(error.get("error_type") and error.get("error_message"))
