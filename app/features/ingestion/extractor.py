from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.features.ingestion.normalizer import NormalizedEvent


class ExtractedRuntimeEvent(BaseModel):
    sdk_name: str
    sdk_version: str

    event_id: str
    event_kind: str
    event_status: str
    event_family: str
    event_phase: str

    service_name: str
    environment: str
    source_version_key: UUID | None = None
    flow_id: str | None = None
    parent_flow_id: str | None = None
    correlation_id: str | None = None
    operation_id: str | None = None
    parent_operation_id: str | None = None

    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None

    event_timestamp: datetime
    duration_ms: float | None = None

    transport: str | None = None
    route: str | None = None
    http_method: str | None = None
    http_url: str | None = None
    http_status_code: int | None = None

    db_system: str | None = None
    db_driver: str | None = None
    db_query_count: int | None = None
    db_failed_query_count: int | None = None
    db_total_duration_ms: float | None = None
    db_slow_query_count: int | None = None
    db_unique_fingerprint_count: int | None = None
    db_repeated_fingerprint_count: int | None = None

    has_error: bool = False
    is_terminal: bool = False
    is_custom_user_step: bool = False
    error_type: str | None = None
    error_message: str | None = None

    raw_event: dict[str, Any]
    classified_event: dict[str, Any]
    indexed_fields: dict[str, Any]
    metadata_json: dict[str, Any]


class EventExtractor:
    @staticmethod
    def extract_events(
        normalized_events: list[NormalizedEvent],
        sdk_name: str,
        sdk_version: str,
    ) -> list[ExtractedRuntimeEvent]:
        return [
            _extract_event(
                normalized_event=normalized_event,
                sdk_name=sdk_name,
                sdk_version=sdk_version,
            )
            for normalized_event in normalized_events
        ]


def _extract_event(
    normalized_event: NormalizedEvent,
    sdk_name: str,
    sdk_version: str,
) -> ExtractedRuntimeEvent:
    return ExtractedRuntimeEvent(
        sdk_name=sdk_name,
        sdk_version=sdk_version,
        event_id=normalized_event.event_id,
        event_kind=normalized_event.event_kind,
        event_status=normalized_event.event_status,
        event_family=normalized_event.event_family,
        event_phase=normalized_event.event_phase,
        service_name=normalized_event.service_name,
        source_version_key=normalized_event.source_version_key,
        environment=normalized_event.environment,
        flow_id=normalized_event.flow_id,
        parent_flow_id=normalized_event.parent_flow_id,
        correlation_id=normalized_event.correlation_id,
        operation_id=normalized_event.operation_id,
        parent_operation_id=normalized_event.parent_operation_id,
        trace_id=normalized_event.trace_id,
        span_id=normalized_event.span_id,
        parent_span_id=normalized_event.parent_span_id,
        event_timestamp=normalized_event.event_timestamp,
        duration_ms=normalized_event.duration_ms,
        transport=normalized_event.transport,
        route=normalized_event.route,
        http_method=normalized_event.http_method,
        http_url=normalized_event.http_url,
        http_status_code=normalized_event.http_status_code,
        db_system=normalized_event.db_system,
        db_driver=normalized_event.db_driver,
        db_query_count=normalized_event.db_query_count,
        db_failed_query_count=normalized_event.db_failed_query_count,
        db_total_duration_ms=normalized_event.db_total_duration_ms,
        db_slow_query_count=normalized_event.db_slow_query_count,
        db_unique_fingerprint_count=normalized_event.db_unique_fingerprint_count,
        db_repeated_fingerprint_count=normalized_event.db_repeated_fingerprint_count,
        has_error=normalized_event.has_error,
        is_terminal=normalized_event.is_terminal,
        is_custom_user_step=normalized_event.is_custom_user_step,
        error_type=normalized_event.error_type,
        error_message=normalized_event.error_message,
        raw_event=normalized_event.original.event.model_dump(mode="json"),
        classified_event=normalized_event.original.model_dump(mode="json"),
        indexed_fields=_build_indexed_fields(normalized_event),
        metadata_json={
            "extractor": "ingestion.extractor",
            "schema": "raw_runtime_event.v1",
            "normalized_metadata": normalized_event.normalized_metadata,
        },
    )


def _build_indexed_fields(normalized_event: NormalizedEvent) -> dict[str, Any]:
    event = normalized_event.original.event

    indexed_fields: dict[str, Any] = {
        "event": {
            "kind": normalized_event.event_kind,
            "status": normalized_event.event_status,
            "family": normalized_event.event_family,
            "phase": normalized_event.event_phase,
            "is_terminal": normalized_event.is_terminal,
            "is_custom_user_step": normalized_event.is_custom_user_step,
        },
        "identity": {
            "flow_id": normalized_event.flow_id,
            "parent_flow_id": normalized_event.parent_flow_id,
            "correlation_id": normalized_event.correlation_id,
            "operation_id": normalized_event.operation_id,
            "parent_operation_id": normalized_event.parent_operation_id,
            "trace_id": normalized_event.trace_id,
            "span_id": normalized_event.span_id,
            "parent_span_id": normalized_event.parent_span_id,
        },
        "http": {
            "transport": normalized_event.transport,
            "route": normalized_event.route,
            "method": normalized_event.http_method,
            "url": normalized_event.http_url,
            "status_code": normalized_event.http_status_code,
        },
        "db": {
            "system": normalized_event.db_system,
            "driver": normalized_event.db_driver,
            "query_count": normalized_event.db_query_count,
            "failed_query_count": normalized_event.db_failed_query_count,
            "total_duration_ms": normalized_event.db_total_duration_ms,
            "slow_query_count": normalized_event.db_slow_query_count,
            "unique_fingerprint_count": normalized_event.db_unique_fingerprint_count,
            "repeated_fingerprint_count": (
                normalized_event.db_repeated_fingerprint_count
            ),
        },
        "error": {
            "has_error": normalized_event.has_error,
            "type": normalized_event.error_type,
            "message": normalized_event.error_message,
        },
    }

    if event.otel and event.otel.spans:
        indexed_fields["otel"] = {
            "span_count": len(event.otel.spans),
            "request_span_name": (
                event.otel.request_span.name if event.otel.request_span else None
            ),
            "request_span_kind": (
                event.otel.request_span.kind if event.otel.request_span else None
            ),
        }

    if event.database and event.database.summary:
        summary = event.database.summary
        indexed_fields["db"].update(
            {
                "operation_counts": summary.operation_counts,
                "table_counts": summary.table_counts,
                "top_query_fingerprint_ids": [
                    query.fingerprint_id for query in summary.top_queries
                ],
                "insight_count": len(summary.insights),
            }
        )

    if event.request:
        request_fields: dict[str, Any] = {}
        if event.request.expected_body_schema is not None:
            request_fields["has_expected_body_schema"] = True
        if event.request.body is not None:
            request_fields["has_body"] = True
        if request_fields:
            indexed_fields["request"] = request_fields

    return indexed_fields
