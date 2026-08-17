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


def evaluate_failed_operation(
    *,
    operation: dict[str, Any],
    timeline: list[dict[str, Any]],
) -> FlowDiagnosticItem | None:
    operation_id = operation.get("operation_id")

    if not operation_id:
        return None
    
    operation_events = _get_operation_events(operation=operation, timeline=timeline)
    latest_terminal_event = _get_latest_terminal_event(events=operation_events)
    if not latest_terminal_event:
        return None
    if latest_terminal_event.get("event_phase") == "failed":
        return FlowDiagnosticItem(
            item_id=f"operation.failed:{operation_id}",
            kind=DiagnosticItemKind.FINDING,
            rule_id="operation.failed",
            rule_version=1,
            severity=DiagnosticSeverity.ERROR,
            title="Operation failed",
            description=(
                "The operation has a terminal event with event_phase == 'failed'."
            ),
        evidence_references=[
        DiagnosticEvidenceReference(
            evidence_type=DiagnosticEvidenceType.OPERATION,
            record_id=operation_id,
        ),
        DiagnosticEvidenceReference(
            evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
            record_id=latest_terminal_event["event_id"],
        ),
],
        )
    return None

def _get_operation_events(
    *,
    operation: dict[str, Any],
    timeline: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Return timeline events referenced by operation.event_ids.
    """
    operation_event_ids = set(operation.get("event_ids") or [])
    if not operation_event_ids:
        return []

    return [event for event in timeline if event.get("event_id") in operation_event_ids]


def _get_latest_terminal_event(
    *,
    events: list[dict[str, Any]],
) -> dict[str, Any] | None:
    for event in reversed(events):
        if event.get("event_phase") in {"completed", "failed", "dropped"} and event.get("is_terminal") is True:
            return event
    return None

def evaluate_missing_operation_completion(
    *,
    operation: dict[str, Any],
    timeline: list[dict[str, Any]],
) -> FlowDiagnosticItem | None:

    operation_id = operation.get("operation_id")
    
    if not operation_id:
        return None
    operation_events = _get_operation_events(
        operation=operation,
        timeline=timeline,
    )
    if _has_started_event(events=operation_events) and not _get_latest_terminal_event(events=operation_events):
        return FlowDiagnosticItem(
            item_id=f"operation.missing_completion:{operation_id}",
            kind=DiagnosticItemKind.FINDING,
            rule_id="operation.missing_completion",
            rule_version=1,
            severity=DiagnosticSeverity.WARNING,
            title="Operation missing completion",
            description=(
                "The operation has at least one started event but no terminal event."
            ),
            evidence_references=[
                DiagnosticEvidenceReference(
                    evidence_type=DiagnosticEvidenceType.OPERATION,
                    record_id=operation_id,
                ),
            ],
        )
    return None


def evaluate_orphaned_operation(
    *,
    operation: dict[str, Any],
    reconstruction_version: int,
) -> FlowDiagnosticItem | None:
    if reconstruction_version != 1:
        return None
    
    operation_id = operation.get("operation_id")
    if not operation_id:
        return None
    if operation.get("parent_operation_id") is None:
        return None
    
    return FlowDiagnosticItem(
        item_id=f"operation.orphaned:{operation_id}",
        kind=DiagnosticItemKind.FINDING,
        rule_id="operation.orphaned",
        rule_version=1,
        severity=DiagnosticSeverity.WARNING,
        title="Operation orphaned",
        description=(
            "The persisted top-level operation references a parent operation "
            "that could not be attached during reconstruction."
        ),
        evidence_references=[
            DiagnosticEvidenceReference(
                evidence_type=DiagnosticEvidenceType.OPERATION,
                record_id=operation_id,
            ),
        ],
    ) 
    


def evaluate_parent_child_status_mismatch(
    *,
    parent_operation: dict[str, Any],
    child_operation: dict[str, Any],
    timeline: list[dict[str, Any]],
) -> FlowDiagnosticItem | None:

    
    parent_operation_id = parent_operation.get("operation_id")
    child_operation_id = child_operation.get("operation_id")

    if not parent_operation_id or not child_operation_id:
        return None
    if not _is_child_operation(parent_operation=parent_operation, child_operation=child_operation):
        return None
    parent_operation_events = _get_operation_events(
        operation=parent_operation,
        timeline=timeline,
    )
    child_operation_events = _get_operation_events(
        operation=child_operation,
        timeline=timeline,
    )
    child_latest_terminal_event = _get_latest_terminal_event(events=child_operation_events)
    parent_latest_terminal_event = _get_latest_terminal_event(events=parent_operation_events)
    
    if not child_latest_terminal_event or not parent_latest_terminal_event:
        return None
    if child_latest_terminal_event.get("event_phase") == "failed" and parent_latest_terminal_event.get("event_phase") == "completed":
        return FlowDiagnosticItem(
            item_id=f"operation.parent_child_status_mismatch:{parent_operation_id}:{child_operation_id}",
            kind=DiagnosticItemKind.FINDING,
            rule_id="operation.parent_child_status_mismatch",
            rule_version=1,
            severity=DiagnosticSeverity.WARNING,
            title="Parent-child operation status mismatch",
            description=(
                "The child operation has a terminal event with event_phase == 'failed' "
                "while the parent operation has a terminal event with event_phase == 'completed'."
            ),
            evidence_references=[
                DiagnosticEvidenceReference(
                    evidence_type=DiagnosticEvidenceType.OPERATION,
                    record_id=parent_operation_id,
                ),
                DiagnosticEvidenceReference(
                    evidence_type=DiagnosticEvidenceType.OPERATION,
                    record_id=child_operation_id,
                ),
                DiagnosticEvidenceReference(
                    evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                    record_id=child_latest_terminal_event["event_id"],
                ),
                DiagnosticEvidenceReference(
                    evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                    record_id=parent_latest_terminal_event["event_id"],
                ),
            ],
        )
    return None
        
    
    


def _has_started_event(
    *,
    events: list[dict[str, Any]],
) -> bool:
    for event in events:
        if event.get("event_phase") == "started":
            return True
    return False


def _is_child_operation(
    *,
    parent_operation: dict[str, Any],
    child_operation: dict[str, Any],
) -> bool:
    return child_operation.get("parent_operation_id") == parent_operation.get("operation_id")