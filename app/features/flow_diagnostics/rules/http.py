from __future__ import annotations

from typing import Any

from features.flow_diagnostics.enums import (
    DiagnosticEvidenceType,
    DiagnosticItemKind,
    DiagnosticSeverity,
)

from app.features.flow_diagnostics.schemas import (
    DiagnosticEvidenceReference,
    FlowDiagnosticItem,
)


def evaluate_http_rules(
    *,
    request: dict[str, Any],
    timeline: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    http_status_code: int | None,
) -> list[FlowDiagnosticItem]:
    """
    Evaluate all HTTP diagnostic rules.

    Rules:
    - http.failed_completion
    - http.missing_request_completion
    - http.error_success_status_mismatch
    """
    ...


def evaluate_failed_http_completion(
    *,
    request: dict[str, Any],
    timeline: list[dict[str, Any]],
    http_status_code: int | None,
) -> FlowDiagnosticItem | None:
    """
    Evaluate http.failed_completion.

    Trigger when the selected HTTP completion:
    - has event_phase == "failed"
    - has status == "failed" or "error"
    - or has http_status_code >= 400

    Do not use global terminal_state.
    """
    completion_event_id = request.get("completion_event_id")

    if completion_event_id is None:
        return None

    completion_event = next(
        (event for event in timeline if event.get("event_id") == completion_event_id),
        None,
    )

    if completion_event is None:
        return None

    event_phase = str(completion_event.get("event_phase") or "").lower()
    status = str(completion_event.get("status") or "").lower()

    failed_by_event = event_phase == "failed" or status in {"failed", "error"}

    failed_by_http_status = http_status_code is not None and http_status_code >= 400

    if not failed_by_event and not failed_by_http_status:
        return None

    if http_status_code is not None and 400 <= http_status_code < 500:
        severity = DiagnosticSeverity.WARNING
    else:
        severity = DiagnosticSeverity.ERROR

    status_description = (
        f"HTTP status {http_status_code}"
        if http_status_code is not None
        else f"event status '{status or event_phase}'"
    )

    return FlowDiagnosticItem(
        item_id=f"http.failed_completion:{completion_event_id}",
        kind=DiagnosticItemKind.FINDING,
        rule_id="http.failed_completion",
        rule_version=1,
        severity=severity,
        title="HTTP request failed",
        description=(
            f"The selected HTTP request completion indicates failure via "
            f"{status_description}."
        ),
        evidence_references=[
            DiagnosticEvidenceReference(
                evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                record_id=completion_event_id,
            )
        ],
    )


def evaluate_missing_request_completion(
    *,
    request: dict[str, Any],
) -> FlowDiagnosticItem | None:
    """
    Evaluate http.missing_request_completion.

    Trigger when:
    - start_event_id is present
    - completion_event_id is absent

    This describes the reconstruction evidence snapshot.
    It does not diagnose a timeout.
    """
    start_event_id = request.get("start_event_id")
    completion_event_id = request.get("completion_event_id")

    if start_event_id is None:
        return None

    if completion_event_id is not None:
        return None

    return FlowDiagnosticItem(
        item_id=f"http.missing_request_completion:{start_event_id}",
        kind=DiagnosticItemKind.FINDING,
        rule_id="http.missing_request_completion",
        rule_version=1,
        severity=DiagnosticSeverity.WARNING,
        title="HTTP request completion missing",
        description=(
            "The HTTP request started, but no request completion event "
            "was present in the reconstructed evidence."
        ),
        evidence_references=[
            DiagnosticEvidenceReference(
                evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                record_id=start_event_id,
            )
        ],
    )


def evaluate_error_success_status_mismatch(
    *,
    request: dict[str, Any],
    timeline: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    http_status_code: int | None,
) -> FlowDiagnosticItem | None:
    """
    Evaluate http.error_success_status_mismatch.

    Trigger when the selected HTTP completion event:
    - has explicit error evidence
    - and has HTTP status 200-399

    Error evidence and the successful HTTP status must belong
    to the same completion event.
    """
    ...


def _find_timeline_event(
    *,
    event_id: str,
    timeline: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """
    Find the persisted timeline event with the given event_id.
    """
    ...


def _find_error(
    *,
    event_id: str,
    errors: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """
    Find the reconstructed explicit error entry for event_id.
    """
    ...


def _is_failed_http_completion(
    *,
    completion_event: dict[str, Any],
    http_status_code: int | None,
) -> bool:
    """
    Apply the locked http.failed_completion trigger.
    """
    ...


def _get_http_failure_severity(
    *,
    http_status_code: int | None,
):
    """
    Severity policy:

    400-499 -> warning
    500+    -> error
    failed/error without status -> error
    """
    ...
