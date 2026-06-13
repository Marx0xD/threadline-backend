from datetime import datetime, timezone

from app.features.ingestion.schemas import (
    DatabaseQuery,
    DatabaseSummary,
    DatabaseTelemetry,
    DatabaseTelemetryMode,
    EventBatchRequest,
    HttpRequestEventFields,
    OtelTraceEventFields,
    ThreadlineEvent,
)
from app.features.ingestion.validators import ValidationIssue, validate_event_batch


def make_batch(events: list[ThreadlineEvent]) -> EventBatchRequest:
    return EventBatchRequest(
        sdk_name="threadline-python-sdk",
        sdk_version="0.1.0",
        events=events,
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
        "request": HttpRequestEventFields(
            method="GET",
            url="https://example.test/orders",
        ),
    }
    data.update(overrides)
    return ThreadlineEvent(**data)


def issue_codes(issues: list[ValidationIssue]) -> set[str]:
    return {issue.code for issue in issues}


def test_valid_http_started_event_passes() -> None:
    result = validate_event_batch(make_batch([make_event()]))

    assert result.valid is True
    assert result.errors == []
    assert result.warnings == []


def test_valid_http_completed_event_passes() -> None:
    event = make_event(
        event_kind="http.request.completed",
        status="completed",
        metadata={"status_code": 200},
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert result.errors == []
    assert result.warnings == []


def test_empty_batch_fails() -> None:
    result = validate_event_batch(make_batch([]))

    assert result.valid is False
    assert "empty_events" in issue_codes(result.errors)


def test_event_missing_identity_fails() -> None:
    event = make_event(
        flow_id=None,
        correlation_id=None,
        operation_id=None,
        otel=None,
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is False
    assert "missing_runtime_identity" in issue_codes(result.errors)


def test_http_event_without_request_fails() -> None:
    event = make_event(request=None)

    result = validate_event_batch(make_batch([event]))

    assert result.valid is False
    assert "missing_http_request" in issue_codes(result.errors)


def test_http_completed_event_without_status_code_gives_warning() -> None:
    event = make_event(event_kind="http.request.completed", status="completed")

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert "missing_http_status_code" in issue_codes(result.warnings)


def test_db_summary_completed_without_database_fails() -> None:
    event = make_event(
        event_kind="db.summary.completed",
        status="completed",
        database=None,
        request=None,
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is False
    assert "missing_database" in issue_codes(result.errors)


def test_db_summary_completed_without_database_summary_fails() -> None:
    event = make_event(
        event_kind="db.summary.completed",
        status="completed",
        database=DatabaseTelemetry(mode=DatabaseTelemetryMode.SUMMARY),
        request=None,
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is False
    assert "missing_database_summary" in issue_codes(result.errors)


def test_db_query_completed_without_database_query_fails() -> None:
    event = make_event(
        event_kind="db.query.completed",
        status="completed",
        database=DatabaseTelemetry(mode=DatabaseTelemetryMode.DEBUG),
        request=None,
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is False
    assert "missing_database_query" in issue_codes(result.errors)


def test_otel_exists_without_trace_id_gives_warning() -> None:
    event = make_event(otel=OtelTraceEventFields())

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert "missing_otel_trace_id" in issue_codes(result.warnings)


def test_parent_flow_id_without_parent_operation_id_gives_warning() -> None:
    event = make_event(parent_flow_id="flow-parent")

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert "missing_parent_operation_id" in issue_codes(result.warnings)


def test_unknown_status_gives_warning() -> None:
    event = make_event(status="mystery")

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert "unknown_status" in issue_codes(result.warnings)


def test_db_summary_completed_with_summary_passes() -> None:
    event = make_event(
        event_kind="db.summary.completed",
        status="completed",
        database=DatabaseTelemetry(
            mode=DatabaseTelemetryMode.SUMMARY,
            summary=DatabaseSummary(),
        ),
        request=None,
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert result.errors == []


def test_db_query_completed_with_query_passes() -> None:
    event = make_event(
        event_kind="db.query.completed",
        status="completed",
        database=DatabaseTelemetry(
            mode=DatabaseTelemetryMode.DEBUG,
            query=DatabaseQuery(statement_summary="select orders"),
        ),
        request=None,
    )

    result = validate_event_batch(make_batch([event]))

    assert result.valid is True
    assert result.errors == []
