from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.features.ingestion.classifier import ClassifiedEvent


class NormalizedEvent(BaseModel):
    original: ClassifiedEvent

    event_id: str
    event_kind: str
    event_status: str

    event_family: str
    event_phase: str

    service_name: str
    environment: str
    event_timestamp: datetime

    flow_id: str | None = None
    parent_flow_id: str | None = None
    correlation_id: str | None = None

    operation_id: str | None = None
    parent_operation_id: str | None = None

    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None

    transport: str | None = None
    route: str | None = None

    http_method: str | None = None
    http_url: str | None = None
    http_status_code: int | None = None

    duration_ms: float | None = None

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
    source_version_key: UUID | None = None

    normalized_metadata: dict[str, Any] = Field(default_factory=dict)


class Normalizer:
    @staticmethod
    def normalize_classified_events(
        classified_events: list[ClassifiedEvent],
    ) -> list[NormalizedEvent]:
        return [
            Normalizer._normalize_event(classified_event)
            for classified_event in classified_events
        ]

    @staticmethod
    def _extract_database_fields(database_info: ClassifiedEvent) -> dict[str, Any]:
        event = database_info.event
        database_events = event.database if event.database else None
        if database_events is None:
            return {
                "db_system": None,
                "db_driver": None,
                "db_query_count": None,
                "db_failed_query_count": None,
                "db_total_duration_ms": None,
                "db_slow_query_count": None,
                "db_unique_fingerprint_count": None,
                "db_repeated_fingerprint_count": None,
            }
        summary = database_events.summary if database_events.summary else None
        query = database_events.query if database_events.query else None
        return {
            "db_system": database_events.system or (query.system if query else None),
            "db_driver": database_events.driver or (query.driver if query else None),
            "db_query_count": summary.query_count if summary else None,
            "db_failed_query_count": summary.failed_query_count if summary else None,
            "db_total_duration_ms": summary.total_duration_ms if summary else None,
            "db_slow_query_count": summary.slow_query_count if summary else None,
            "db_unique_fingerprint_count": (
                summary.unique_fingerprint_count if summary else None
            ),
            "db_repeated_fingerprint_count": (
                summary.repeated_fingerprint_count if summary else None
            ),
        }

    @staticmethod
    def _normalize_event(classified_event: ClassifiedEvent) -> NormalizedEvent:
        event = classified_event.event

        request_span = event.otel.request_span if event.otel else None
        request_span_attrs = request_span.attributes if request_span else {}

        db_summary = (
            event.database.summary
            if event.database and event.database.summary
            else None
        )

        db_query = (
            event.database.query if event.database and event.database.query else None
        )

        trace_id = Normalizer._first_non_empty(
            request_span.trace_id if request_span else None,
            event.otel.trace_id if event.otel else None,
        )

        span_id = request_span.span_id if request_span else None
        parent_span_id = request_span.parent_span_id if request_span else None

        http_method = Normalizer._first_non_empty(
            event.request.method if event.request else None,
            event.metadata.get("method"),
            request_span_attrs.get("http.request.method"),
        )

        http_url = Normalizer._first_non_empty(
            event.request.url if event.request else None,
            request_span_attrs.get("url.full"),
        )

        http_status_code = Normalizer._to_int(
            Normalizer._first_non_empty(
                event.metadata.get("status_code"),
                request_span_attrs.get("http.response.status_code"),
            )
        )

        route = Normalizer._first_non_empty(
            event.route,
            request_span_attrs.get("http.route"),
        )

        duration_ms = Normalizer._first_non_empty(
            request_span.duration_ms if request_span else None,
            db_query.duration_ms if db_query else None,
            db_summary.total_duration_ms if db_summary else None,
        )

        extracted_db_fields = Normalizer._extract_database_fields(classified_event)

        return NormalizedEvent(
            original=classified_event,
            event_id=event.event_id,
            event_kind=event.event_kind,
            event_status=event.status,
            event_family=classified_event.family.value,
            event_phase=classified_event.phase.value,
            service_name=event.service_name,
            environment=event.environment,
            event_timestamp=event.timestamp,
            flow_id=event.flow_id,
            parent_flow_id=event.parent_flow_id,
            correlation_id=event.correlation_id,
            operation_id=event.operation_id,
            parent_operation_id=event.parent_operation_id,
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            transport=event.transport,
            route=route,
            http_method=http_method,
            http_url=http_url,
            http_status_code=http_status_code,
            duration_ms=duration_ms,
            db_system=extracted_db_fields["db_system"],
            db_driver=extracted_db_fields["db_driver"],
            db_query_count=extracted_db_fields["db_query_count"],
            db_failed_query_count=extracted_db_fields["db_failed_query_count"],
            db_total_duration_ms=extracted_db_fields["db_total_duration_ms"],
            db_slow_query_count=extracted_db_fields["db_slow_query_count"],
            db_unique_fingerprint_count=extracted_db_fields[
                "db_unique_fingerprint_count"
            ],
            db_repeated_fingerprint_count=extracted_db_fields[
                "db_repeated_fingerprint_count"
            ],
            has_error=classified_event.has_error,
            is_terminal=classified_event.is_terminal,
            is_custom_user_step=classified_event.is_custom_user_step,
            error_type=event.error.type if event.error else None,
            error_message=event.error.message if event.error else None,
            normalized_metadata={
                "has_otel": event.otel is not None,
                "has_request_span": request_span is not None,
                "has_request": event.request is not None,
                "has_database": event.database is not None,
                "has_db_summary": db_summary is not None,
                "has_db_query": db_query is not None,
            },
            source_version_key=event.source_version_key,
        )

    @staticmethod
    def _first_non_empty(*values: Any) -> Any:
        for value in values:
            if value is not None and value != "":
                return value
        return None

    @staticmethod
    def _to_int(value: Any) -> int | None:
        if value is None:
            return None

        try:
            return int(value)
        except (TypeError, ValueError):
            return None
