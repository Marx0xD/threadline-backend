from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.features.ingestion.classifier import EventClassifier
from app.features.ingestion.extractor import EventExtractor, ExtractedRuntimeEvent
from app.features.ingestion.normalizer import NormalizedEvent, Normalizer
from app.features.ingestion.schemas import (
    DatabaseFingerprintSummary,
    DatabaseQuery,
    DatabaseSummary,
    DatabaseTelemetry,
    DatabaseTelemetryMode,
    EventErrorInfo,
    HttpRequestEventFields,
    OtelSpanEventFields,
    OtelTraceEventFields,
    ThreadlineEvent,
)


def make_event(**overrides: object) -> ThreadlineEvent:
    data = {
        "event_id": "evt-1",
        "timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "service_name": "orders-api",
        "environment": "test",
        "event_kind": "http.request.started",
        "status": "started",
        "correlation_id": "corr-1",
        "flow_id": "flow-1",
        "operation_id": "op-1",
        "transport": "http",
        "route": "/orders/{order_id}",
        "request": HttpRequestEventFields(
            method="GET",
            url="https://example.test/orders/123",
        ),
    }
    data.update(overrides)
    return ThreadlineEvent(**data)


def normalize_events(events: list[ThreadlineEvent]) -> list[NormalizedEvent]:
    classified_events = EventClassifier.classify_events(events)
    return Normalizer.normalize_classified_events(classified_events)


def extract_one(event: ThreadlineEvent) -> ExtractedRuntimeEvent:
    return EventExtractor.extract_events(
        normalized_events=normalize_events([event]),
        sdk_name="threadline-python-sdk",
        sdk_version="0.1.0",
    )[0]


def test_extracts_one_normalized_http_started_event() -> None:
    extracted = extract_one(make_event())

    assert extracted.event_id == "evt-1"
    assert extracted.event_kind == "http.request.started"
    assert extracted.event_status == "started"
    assert extracted.event_family == "http"
    assert extracted.event_phase == "started"
    assert extracted.http_method == "GET"
    assert extracted.http_url == "https://example.test/orders/123"


def test_extracts_one_normalized_http_completed_event_with_status_code() -> None:
    extracted = extract_one(
        make_event(
            event_kind="http.request.completed",
            status="completed",
            metadata={"status_code": "201"},
        )
    )

    assert extracted.event_phase == "completed"
    assert extracted.is_terminal is True
    assert extracted.http_status_code == 201
    assert extracted.indexed_fields["http"]["status_code"] == 201


def test_extracts_one_normalized_db_summary_event() -> None:
    extracted = extract_one(
        make_event(
            event_id="evt-db-1",
            event_kind="db.summary.completed",
            status="completed",
            request=None,
            database=DatabaseTelemetry(
                mode=DatabaseTelemetryMode.SUMMARY,
                system="postgresql",
                driver="asyncpg",
                summary=DatabaseSummary(
                    query_count=8,
                    repeated_fingerprint_count=3,
                    operation_counts={"SELECT": 6, "UPDATE": 2},
                    table_counts={"orders": 8},
                    top_queries=[
                        DatabaseFingerprintSummary(fingerprint_id="fp-1"),
                        DatabaseFingerprintSummary(fingerprint_id="fp-2"),
                    ],
                ),
            ),
        )
    )

    assert extracted.event_family == "database"
    assert extracted.db_query_count == 8
    assert extracted.db_repeated_fingerprint_count == 3
    assert extracted.indexed_fields["db"]["operation_counts"] == {
        "SELECT": 6,
        "UPDATE": 2,
    }
    assert extracted.indexed_fields["db"]["table_counts"] == {"orders": 8}
    assert extracted.indexed_fields["db"]["top_query_fingerprint_ids"] == [
        "fp-1",
        "fp-2",
    ]
    assert extracted.indexed_fields["db"]["insight_count"] == 0


def test_raw_event_is_json_safe() -> None:
    extracted = extract_one(make_event())

    assert isinstance(extracted.raw_event["timestamp"], str)


def test_error_stack_survives_extraction_in_raw_event() -> None:
    traceback_text = """Traceback (most recent call last):
  File "/srv/orders/app/api/orders.py", line 48, in create_order
    raise RuntimeError("order failed")
RuntimeError: order failed
"""

    extracted = extract_one(
        make_event(
            event_kind="http.request.failed",
            status="failed",
            error=EventErrorInfo(
                type="RuntimeError",
                message="order failed",
                stack=traceback_text,
            ),
        )
    )

    assert extracted.raw_event["error"]["stack"] == traceback_text


def test_classified_event_is_json_safe() -> None:
    extracted = extract_one(make_event())

    assert isinstance(extracted.classified_event["event"]["timestamp"], str)
    assert extracted.classified_event["family"] == "http"
    assert extracted.classified_event["phase"] == "started"


def test_indexed_fields_contains_expected_sections() -> None:
    extracted = extract_one(make_event())

    assert {"event", "identity", "http", "db", "error"}.issubset(
        extracted.indexed_fields
    )


def test_indexed_fields_does_not_copy_request_body_or_headers() -> None:
    extracted = extract_one(
        make_event(
            request=HttpRequestEventFields(
                method="POST",
                url="https://example.test/orders",
                headers={"authorization": "secret"},
                body={"card_number": "4111111111111111"},
                expected_body_schema={"type": "object"},
            )
        )
    )

    assert extracted.indexed_fields["request"] == {
        "has_expected_body_schema": True,
        "has_body": True,
    }
    assert "headers" not in extracted.indexed_fields["request"]
    assert "body" not in extracted.indexed_fields["request"]


def test_metadata_json_includes_extractor_name_and_schema() -> None:
    extracted = extract_one(make_event())

    assert extracted.metadata_json["extractor"] == "ingestion.extractor"
    assert extracted.metadata_json["schema"] == "raw_runtime_event.v1"
    assert extracted.metadata_json["normalized_metadata"]["has_request"] is True


def test_extract_events_returns_same_number_of_records_as_input() -> None:
    events = [
        make_event(event_id="evt-1"),
        make_event(
            event_id="evt-2",
            event_kind="http.request.completed",
            status="completed",
            metadata={"status_code": 200},
        ),
    ]

    extracted_events = EventExtractor.extract_events(
        normalized_events=normalize_events(events),
        sdk_name="threadline-python-sdk",
        sdk_version="0.1.0",
    )

    assert len(extracted_events) == len(events)


def test_sdk_name_and_sdk_version_are_copied_into_every_record() -> None:
    events = [make_event(event_id="evt-1"), make_event(event_id="evt-2")]

    extracted_events = EventExtractor.extract_events(
        normalized_events=normalize_events(events),
        sdk_name="threadline-custom-sdk",
        sdk_version="2.3.4",
    )

    assert all(
        extracted.sdk_name == "threadline-custom-sdk"
        and extracted.sdk_version == "2.3.4"
        for extracted in extracted_events
    )


def test_indexed_fields_include_otel_summary_when_spans_exist() -> None:
    request_span = OtelSpanEventFields(
        name="GET /orders/{order_id}",
        trace_id="trace-1",
        span_id="span-1",
        kind="SERVER",
    )

    extracted = extract_one(
        make_event(
            otel=OtelTraceEventFields(
                trace_id="trace-1",
                spans=[
                    request_span,
                    OtelSpanEventFields(
                        name="orders.calculate_total",
                        span_id="span-2",
                        attributes={
                            "threadline.span.kind": "user.function",
                            "code.filepath": "/srv/orders/app/services/orders.py",
                            "code.function": "calculate_total",
                            "code.lineno": 12,
                        },
                    ),
                ],
                request_span=request_span,
            )
        )
    )

    assert extracted.indexed_fields["otel"] == {
        "span_count": 2,
        "request_span_name": "GET /orders/{order_id}",
        "request_span_kind": "SERVER",
    }
    assert extracted.raw_event["otel"]["spans"][1]["attributes"] == {
        "threadline.span.kind": "user.function",
        "code.filepath": "/srv/orders/app/services/orders.py",
        "code.function": "calculate_total",
        "code.lineno": 12,
    }


@pytest.mark.parametrize(
    "event_overrides",
    [
        pytest.param({}, id="http"),
        pytest.param(
            {
                "event_kind": "db.summary.completed",
                "status": "completed",
                "request": None,
                "database": DatabaseTelemetry(
                    mode=DatabaseTelemetryMode.SUMMARY,
                    summary=DatabaseSummary(query_count=2),
                ),
            },
            id="database-summary",
        ),
        pytest.param(
            {
                "event_kind": "db.query.completed",
                "status": "completed",
                "request": None,
                "database": DatabaseTelemetry(
                    mode=DatabaseTelemetryMode.DEBUG,
                    query=DatabaseQuery(
                        system="postgresql",
                        driver="asyncpg",
                        duration_ms=12.5,
                    ),
                ),
            },
            id="database-query",
        ),
        pytest.param(
            {
                "event_kind": "otel.span.completed",
                "status": "completed",
                "request": None,
                "otel": OtelTraceEventFields(
                    trace_id="trace-1",
                    spans=[OtelSpanEventFields(name="worker", span_id="span-1")],
                ),
            },
            id="opentelemetry",
        ),
        pytest.param(
            {
                "event_kind": "service.lifecycle.started",
                "status": "started",
                "request": None,
            },
            id="lifecycle",
        ),
        pytest.param(
            {
                "event_kind": "worker.error.failed",
                "status": "failed",
                "request": None,
                "error": EventErrorInfo(type="RuntimeError", message="worker failed"),
            },
            id="error",
        ),
        pytest.param(
            {
                "event_kind": "order.status.transition",
                "status": "unknown",
                "request": None,
            },
            id="transition",
        ),
        pytest.param(
            {
                "event_kind": "user.checkout.step",
                "status": "seen",
                "request": None,
            },
            id="custom",
        ),
    ],
)
def test_source_version_key_is_preserved_through_every_pipeline_branch(
    event_overrides: dict[str, object],
) -> None:
    source_version_key = uuid4()
    event = make_event(source_version_key=source_version_key, **event_overrides)
    original_event = event.model_dump()

    normalized = normalize_events([event])[0]
    extracted = EventExtractor.extract_events(
        normalized_events=[normalized],
        sdk_name="threadline-python-sdk",
        sdk_version="0.1.0",
    )[0]

    assert event.model_dump() == original_event
    assert normalized.source_version_key == source_version_key
    assert isinstance(normalized.source_version_key, UUID)
    assert extracted.source_version_key == source_version_key
    assert isinstance(extracted.source_version_key, UUID)
    assert extracted.source_version_key == event.source_version_key

    assert (
        normalized.event_id,
        normalized.event_kind,
        normalized.event_status,
        normalized.service_name,
        normalized.environment,
        normalized.event_timestamp,
    ) == (
        event.event_id,
        event.event_kind,
        event.status,
        event.service_name,
        event.environment,
        event.timestamp,
    )
    assert (
        extracted.event_id,
        extracted.event_kind,
        extracted.event_status,
        extracted.service_name,
        extracted.environment,
        extracted.event_timestamp,
    ) == (
        normalized.event_id,
        normalized.event_kind,
        normalized.event_status,
        normalized.service_name,
        normalized.environment,
        normalized.event_timestamp,
    )


def test_missing_source_version_key_remains_none_through_pipeline() -> None:
    event = make_event(source_version_key=None)

    normalized = normalize_events([event])[0]
    extracted = EventExtractor.extract_events(
        normalized_events=[normalized],
        sdk_name="threadline-python-sdk",
        sdk_version="0.1.0",
    )[0]

    assert event.source_version_key is None
    assert normalized.source_version_key is None
    assert extracted.source_version_key is None
