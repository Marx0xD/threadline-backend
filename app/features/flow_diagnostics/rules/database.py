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


def evaluate_failed_database_operation(
    *,
    timeline: list[dict[str, Any]],
    database: dict[str, Any],
) -> list[FlowDiagnosticItem]:
    """
    Evaluate database.failed_operation.

    Prefer explicit failed database events.

    If none exist, fall back to a positive failed_query_count
    from the reconstructed database summary.
    """
    items: list[FlowDiagnosticItem] = []

    failed_db_events = _get_failed_database_events(
        timeline=timeline,
    )

    if failed_db_events:
        for failed_db_event in failed_db_events:
            event_id = failed_db_event.get("event_id")

            if not event_id:
                continue

            items.append(
                FlowDiagnosticItem(
                    item_id=f"database.failed_operation:{event_id}",
                    kind=DiagnosticItemKind.FINDING,
                    rule_id="database.failed_operation",
                    rule_version=1,
                    severity=DiagnosticSeverity.ERROR,
                    title="Database operation failed",
                    description=(
                        "A database operation has an explicit failed event."
                    ),
                    evidence_references=[
                        DiagnosticEvidenceReference(
                            evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                            record_id=event_id,
                        )
                    ],
                )
            )

        return items

    failed_query_count = database.get("failed_query_count") or 0

    if failed_query_count <= 0:
        return []

    source_event_id = database.get("source_event_id")

    if not source_event_id:
        return []

    return [
        FlowDiagnosticItem(
            item_id=f"database.failed_operation:aggregate:{source_event_id}",
            kind=DiagnosticItemKind.FINDING,
            rule_id="database.failed_operation",
            rule_version=1,
            severity=DiagnosticSeverity.ERROR,
            title="Database operations failed",
            description=(
                f"Database telemetry reports {failed_query_count} failed "
                "database operation(s)."
            ),
            evidence_references=[
                DiagnosticEvidenceReference(
                    evidence_type=DiagnosticEvidenceType.RUNTIME_EVENT,
                    record_id=source_event_id,
                )
            ],
        )
    ]

def evaluate_slow_query(
    *,
    runtime_events: list[dict[str, Any]],
) -> list[FlowDiagnosticItem]:
    """
    Evaluate database.slow_query.

    Trigger from persisted SDK database insights where:
    - insight_type == "SLOW_QUERY"

    Use the SDK-provided severity.
    Do not derive backend thresholds.
    """
    slow_query_items: list[FlowDiagnosticItem] = []

    insights = _get_insights_by_type(
        runtime_events=runtime_events,
        insight_type="SLOW_QUERY",
    )

    for event_id, insight, provenance_path in insights:
        severity = insight.get("severity")

        if not severity:
            continue

        try:
            mapped_severity = _map_sdk_severity(
                severity=severity,
            )
        except ValueError:
            continue

        message = insight.get("message") or "A slow database query was detected."

        slow_query_items.append(
            FlowDiagnosticItem(
                item_id=(
                    f"database.slow_query:"
                    f"{event_id}:{provenance_path}"
                ),
                kind=DiagnosticItemKind.FINDING,
                rule_id="database.slow_query",
                rule_version=1,
                severity=mapped_severity,
                title="Slow database query detected",
                description=message,
                evidence_references=[
                    DiagnosticEvidenceReference(
                        evidence_type=DiagnosticEvidenceType.DATABASE_INSIGHT,
                        record_id=event_id,
                        path=provenance_path,
                    )
                ],
            )
        )

    return slow_query_items
        
        


def evaluate_repeated_query(
    *,
    runtime_events: list[dict[str, Any]],
) -> list[FlowDiagnosticItem]:
    """
    Evaluate database.repeated_query.

    Trigger from persisted SDK database insights where:
    - insight_type == "repeated_query"

    Use the SDK-provided severity.
    Do not recompute repetition counts.
    """
    
    repeated_query_items: list[FlowDiagnosticItem]= []
    
    insights = _get_insights_by_type(runtime_events=runtime_events,insight_type="REPEATED_QUERY")
    
    for event_id, insight, provenance_path in insights:
        severity = insight.get("severity")
        
        if not severity:
            continue
        
        try:
            mapped_severity = _map_sdk_severity(
                severity=severity,
            )
        except ValueError:
            continue
        message = insight.get("message") or "A repeated database query pattern was detected."
        repeated_query_items.append(
            FlowDiagnosticItem(
                item_id=(
                    f"database.repeated_query:"
                    f"{event_id}:{provenance_path}"
                ),
                kind=DiagnosticItemKind.FINDING,
                rule_id="database.repeated_query",
                rule_version=1,
                severity=mapped_severity,
                title="Repeated database query detected",
                description=message,
                evidence_references=[
                    DiagnosticEvidenceReference(
                        evidence_type=DiagnosticEvidenceType.DATABASE_INSIGHT,
                        record_id=event_id,
                        path=provenance_path,
                    )
                ],
            )
        )

    return repeated_query_items
def evaluate_n_plus_one_candidate(
    *,
    runtime_events: list[dict[str, Any]],
) -> list[FlowDiagnosticItem]:
    """
    Evaluate database.n_plus_one_candidate.

    Trigger from persisted SDK database insights where:
    - insight_type == "POSSIBLE_N_PLUS_ONE"

    Use the SDK-provided severity.
    Do not independently detect N+1 behavior.
    """
    n_plus_one_items: list[FlowDiagnosticItem] = []

    insights = _get_insights_by_type(
        runtime_events=runtime_events,
        insight_type="POSSIBLE_N_PLUS_ONE",
    )

    for event_id, insight, provenance_path in insights:
        severity = insight.get("severity")

        if not severity:
            continue

        try:
            mapped_severity = _map_sdk_severity(
                severity=severity,
            )
        except ValueError:
            continue

        message = (
            insight.get("message")
            or "A possible N+1 database query pattern was detected."
        )

        n_plus_one_items.append(
            FlowDiagnosticItem(
                item_id=(
                    f"database.n_plus_one_candidate:"
                    f"{event_id}:{provenance_path}"
                ),
                kind=DiagnosticItemKind.FINDING,
                rule_id="database.n_plus_one_candidate",
                rule_version=1,
                severity=mapped_severity,
                title="Possible N+1 database query pattern",
                description=message,
                evidence_references=[
                    DiagnosticEvidenceReference(
                        evidence_type=DiagnosticEvidenceType.DATABASE_INSIGHT,
                        record_id=event_id,
                        path=provenance_path,
                    )
                ],
            )
        )

    return n_plus_one_items
def _get_failed_database_events(
    *,
    timeline: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Return explicit database events whose event_phase indicates failure.
    """
    return [
        event
        for event in timeline
        if event.get("event_family") == "database"
        and event.get("event_phase") == "failed"
    ]


def _get_database_insights(
    *,
    runtime_event: dict[str, Any],
) -> list[tuple[dict[str, Any], str]]:
    """
    Return database insights from a runtime event.

    Each tuple contains:
    - insight dict
    - exact provenance path

    Supported locations:
    - raw_event.database.insights
    - raw_event.database.summary.insights
    - raw_event.database.scope.insights
    """
    raw_event = runtime_event.get("raw_event") or {}
    database = raw_event.get("database")
    insights: list[tuple[dict[str, Any], str]] = []
    if not database:
        return []
    database_insights = database.get("insights") or []
    for index, insight in enumerate(database_insights):
        insights.append(
            (
                insight,
                f"raw_event.database.insights[{index}]",
            )
        )

    summary = database.get("summary") or {}
    summary_insights = summary.get("insights") or []

    for index, insight in enumerate(summary_insights):
        insights.append(
            (
                insight,
                f"raw_event.database.summary.insights[{index}]",
            )
        )

    scope = database.get("scope") or {}
    scope_insights = scope.get("insights") or []

    for index, insight in enumerate(scope_insights):
        insights.append(
            (
                insight,
                f"raw_event.database.scope.insights[{index}]",
            )
        )

    return insights


def _get_insights_by_type(
    *,
    runtime_events: list[dict[str, Any]],
    insight_type: str,
) -> list[tuple[str, dict[str, Any], str]]:
    """
    Return matching database insights.

    Each tuple contains:
    - runtime event_id
    - insight dict
    - exact provenance path
    """
    insights_by_type: list[tuple[str, dict[str, Any], str]] = []

    for runtime_event in runtime_events:
        event_id = runtime_event.get("event_id")

        if not event_id:
            continue

        insights = _get_database_insights(
            runtime_event=runtime_event,
        )

        for insight, provenance_path in insights:
            if insight.get("insight_type") != insight_type:
                continue

            insights_by_type.append(
                (
                    event_id,
                    insight,
                    provenance_path,
                )
            )

    return insights_by_type


def _map_sdk_severity(
    *,
    severity: str,
) -> DiagnosticSeverity:
    """
    Map SDK database insight severity.

    INFO     -> INFO
    WARNING  -> WARNING
    CRITICAL -> CRITICAL
    """
    normalized_severity = severity.upper()

    severity_map = {
        "INFO": DiagnosticSeverity.INFO,
        "WARNING": DiagnosticSeverity.WARNING,
        "CRITICAL": DiagnosticSeverity.CRITICAL,
    }

    if normalized_severity not in severity_map:
        raise ValueError(
            f"Unsupported SDK database insight severity: {severity}"
        )

    return severity_map[normalized_severity]