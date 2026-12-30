from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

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
from app.features.ingestion.validators import (
    ValidationIssue,
    validate_event_batch,
    validate_source_version_consistency,
)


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


def test_missing_event_list_follows_existing_batch_validation_behavior() -> None:
    batch = EventBatchRequest.model_construct(
        sdk_name="threadline-python-sdk",
        sdk_version="0.1.0",
        events=None,
    )

    result = validate_event_batch(batch)

    assert result.valid is False
    assert issue_codes(result.errors) == {"missing_events"}


def test_identical_source_version_keys_are_consistent_including_repeats() -> None:
    source_version_key = uuid4()
    events = [
        make_event(event_id=f"evt-{index}", source_version_key=source_version_key)
        for index in range(3)
    ]

    assert validate_source_version_consistency(events) == []
    assert validate_event_batch(make_batch(events)).valid is True


def test_different_source_version_key_reports_the_correct_event_index() -> None:
    source_version_key = uuid4()
    events = [
        make_event(event_id="evt-0", source_version_key=source_version_key),
        make_event(event_id="evt-1", source_version_key=source_version_key),
        make_event(event_id="evt-2", source_version_key=uuid4()),
    ]

    issues = validate_source_version_consistency(events)

    assert len(issues) == 1
    assert issues[0].code == "inconsistent_source_version_key"
    assert issues[0].event_id == "evt-2"
    assert issues[0].event_index == 2
    assert issues[0].field == "source_version_key"
    assert issue_codes(validate_event_batch(make_batch(events)).errors) == {
        "inconsistent_source_version_key"
    }


def test_missing_source_version_key_does_not_add_a_consistency_error() -> None:
    events = [
        make_event(event_id="evt-0", source_version_key=uuid4()),
        make_event(event_id="evt-1", source_version_key=None),
    ]

    result = validate_event_batch(make_batch(events))

    assert "inconsistent_source_version_key" not in issue_codes(result.errors)


def test_malformed_source_version_key_is_rejected_by_schema() -> None:
    with pytest.raises(ValidationError) as exc_info:
        make_event(source_version_key="not-a-uuid")

    assert exc_info.value.errors()[0]["loc"] == ("source_version_key",)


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
