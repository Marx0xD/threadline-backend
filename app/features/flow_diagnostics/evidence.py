from __future__ import annotations

from uuid import UUID

from app.features.flow_diagnostics.enums import DiagnosticEvidenceType
from app.features.flow_diagnostics.schemas import DiagnosticEvidenceReference


def reconstructed_case_evidence(
    *,
    reconstructed_flow_case_id: UUID | str,
    path: str | None = None,
) -> DiagnosticEvidenceReference:
    return DiagnosticEvidenceReference(
        evidence_type=DiagnosticEvidenceType.RECONSTRUCTED_CASE,
        record_id=str(reconstructed_flow_case_id),
        path=path,
    )


def runtime_event_evidence(
    *,
    event_id: str,
    path: str | None = None,
) -> DiagnosticEvidenceReference:
    return DiagnosticEvidenceReference(
        evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
        record_id=event_id,
        path=path,
    )


def operation_evidence(
    *,
    operation_id: str,
    path: str | None = None,
) -> DiagnosticEvidenceReference:
    return DiagnosticEvidenceReference(
        evidence_type=DiagnosticEvidenceType.OPERATION,
        record_id=operation_id,
        path=path,
    )


def database_insight_evidence(
    *,
    event_id: str,
    path: str,
) -> DiagnosticEvidenceReference:
    return DiagnosticEvidenceReference(
        evidence_type=DiagnosticEvidenceType.DATABASE_INSIGHT,
        record_id=event_id,
        path=path,
    )


def database_summary_insight_path(*, index: int) -> str:
    _validate_insight_index(index)
    return f"raw_event.database.summary.insights[{index}]"


def database_scope_insight_path(*, index: int) -> str:
    _validate_insight_index(index)
    return f"raw_event.database.scope.insights[{index}]"


def database_insight_path(*, index: int) -> str:
    _validate_insight_index(index)
    return f"raw_event.database.insights[{index}]"


def _validate_insight_index(index: int) -> None:
    if index < 0:
        raise ValueError("database insight index cannot be negative")