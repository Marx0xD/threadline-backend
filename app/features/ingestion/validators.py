from collections.abc import Mapping
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.features.ingestion.schemas import EventBatchRequest, ThreadlineEvent

IssueSeverity = Literal["error", "warning"]

KNOWN_STATUSES = {"started", "completed", "failed", "error", "dropped"}
FAILURE_STATUSES = {"failed", "error"}


class ValidationIssue(BaseModel):
    code: str
    message: str
    severity: IssueSeverity
    event_id: str | None = None
    event_index: int | None = None
    field: str | None = None


class ValidationResult(BaseModel):
    valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


def validate_event_batch(batch: EventBatchRequest) -> ValidationResult:
    issues: list[ValidationIssue] = []

    if not _has_text(getattr(batch, "sdk_name", None)):
        issues.append(
            _batch_issue(
                "missing_sdk_name",
                "sdk_name is required.",
                "error",
                "sdk_name",
            )
        )

    if not _has_text(getattr(batch, "sdk_version", None)):
        issues.append(
            _batch_issue(
                "missing_sdk_version",
                "sdk_version is required.",
                "error",
                "sdk_version",
            )
        )

    events = getattr(batch, "events", None)
    if events is None:
        issues.append(
            _batch_issue("missing_events", "events is required.", "error", "events")
        )
    elif not events:
        issues.append(
            _batch_issue(
                "empty_events",
                "events must contain at least one event.",
                "error",
                "events",
            )
        )
    else:
        for index, event in enumerate(events):
            issues.extend(validate_single_event(event, index))
        issues.extend(validate_source_version_consistency(events))

    return _result_from_issues(issues)


def validate_source_version_consistency(
    events: list[ThreadlineEvent],
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    expected_source_version_key: UUID | None = None

    for index, event in enumerate(events):
        source_version_key = getattr(event, "source_version_key", None)

        # Missing values are handled by the surrounding schema/field contract.
        if source_version_key is None:
            continue

        if expected_source_version_key is None:
            expected_source_version_key = source_version_key
            continue

        if source_version_key != expected_source_version_key:
            issues.append(
                _event_issue(
                    "inconsistent_source_version_key",
                    "All events in a batch must use the same source_version_key.",
                    "error",
                    event,
                    index,
                    "source_version_key",
                )
            )

    return issues


def validate_single_event(event: ThreadlineEvent, index: int) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    issues.extend(validate_required_event_fields(event, index))
    issues.extend(validate_runtime_identity(event, index))
    issues.extend(validate_http_event(event, index))
    issues.extend(validate_db_event(event, index))
    issues.extend(validate_otel_event(event, index))
    issues.extend(validate_parent_child_fields(event, index))
    issues.extend(validate_status(event, index))

    return issues


def validate_required_event_fields(
    event: ThreadlineEvent, index: int
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    required_text_fields = [
        ("event_id", "event_id is required."),
        ("service_name", "service_name is required."),
        ("environment", "environment is required."),
        ("event_kind", "event_kind is required."),
        ("status", "status is required."),
    ]

    for field, message in required_text_fields:
        if not _has_text(getattr(event, field, None)):
            issues.append(
                _event_issue(f"missing_{field}", message, "error", event, index, field)
            )

    if getattr(event, "timestamp", None) is None:
        issues.append(
            _event_issue(
                "missing_timestamp",
                "timestamp is required.",
                "error",
                event,
                index,
                "timestamp",
            )
        )

    return issues


def validate_runtime_identity(
    event: ThreadlineEvent, index: int
) -> list[ValidationIssue]:
    otel = getattr(event, "otel", None)
    trace_id = getattr(otel, "trace_id", None) if otel is not None else None

    if any(
        _has_text(value)
        for value in [
            getattr(event, "flow_id", None),
            getattr(event, "correlation_id", None),
            getattr(event, "operation_id", None),
            trace_id,
        ]
    ):
        return []

    return [
        _event_issue(
            "missing_runtime_identity",
            "At least one runtime identity is required: flow_id, correlation_id, operation_id, or otel.trace_id.",
            "error",
            event,
            index,
        )
    ]


def validate_http_event(event: ThreadlineEvent, index: int) -> list[ValidationIssue]:
    event_kind = _normalized_text(getattr(event, "event_kind", None))
    if event_kind is None or not event_kind.startswith("http.request."):
        return []

    issues: list[ValidationIssue] = []
    request = getattr(event, "request", None)
    if request is None:
        issues.append(
            _event_issue(
                "missing_http_request",
                "HTTP request events require request details.",
                "error",
                event,
                index,
                "request",
            )
        )
    else:
        if not _has_text(getattr(request, "method", None)):
            issues.append(
                _event_issue(
                    "missing_http_request_method",
                    "HTTP request events should include request.method.",
                    "warning",
                    event,
                    index,
                    "request.method",
                )
            )

        request_url = getattr(request, "url", None)
        if not _has_text(request_url):
            issues.append(
                _event_issue(
                    "missing_http_request_url",
                    "HTTP request events should include request.url.",
                    "warning",
                    event,
                    index,
                    "request.url",
                )
            )

        if not _has_text(getattr(event, "route", None)) and not _has_text(request_url):
            issues.append(
                _event_issue(
                    "missing_http_route_or_url",
                    "HTTP request events should include route or request.url.",
                    "warning",
                    event,
                    index,
                )
            )

    if event_kind == "http.request.completed" and not _has_http_status_code(event):
        issues.append(
            _event_issue(
                "missing_http_status_code",
                "Completed HTTP request events should include a response status code.",
                "warning",
                event,
                index,
                "metadata.status_code",
            )
        )

    if (
        event_kind == "http.request.failed"
        and getattr(event, "error", None) is None
        and not _status_indicates_failure(getattr(event, "status", None))
    ):
        issues.append(
            _event_issue(
                "weak_http_failure_signal",
                "Failed HTTP request events should include error details or a failure status.",
                "warning",
                event,
                index,
                "error",
            )
        )

    return issues


def validate_db_event(event: ThreadlineEvent, index: int) -> list[ValidationIssue]:
    event_kind = _normalized_text(getattr(event, "event_kind", None))
    if event_kind is None or not event_kind.startswith("db."):
        return []

    issues: list[ValidationIssue] = []
    database = getattr(event, "database", None)

    if event_kind == "db.query.events_dropped":
        if database is None and not _mapping_has_details(
            getattr(event, "metadata", None)
        ):
            issues.append(
                _event_issue(
                    "missing_db_dropped_details",
                    "Dropped DB query events should include database details or metadata.",
                    "warning",
                    event,
                    index,
                )
            )
        return issues

    if database is None:
        return [
            _event_issue(
                "missing_database",
                "DB events require database details.",
                "error",
                event,
                index,
                "database",
            )
        ]

    if (
        event_kind == "db.summary.completed"
        and getattr(database, "summary", None) is None
    ):
        issues.append(
            _event_issue(
                "missing_database_summary",
                "db.summary.completed events require database.summary.",
                "error",
                event,
                index,
                "database.summary",
            )
        )

    if (
        event_kind in {"db.scope.completed", "db.scope.failed"}
        and getattr(database, "scope", None) is None
    ):
        issues.append(
            _event_issue(
                "missing_database_scope",
                f"{event_kind} events require database.scope.",
                "error",
                event,
                index,
                "database.scope",
            )
        )

    if (
        event_kind
        in {
            "db.query.started",
            "db.query.completed",
            "db.query.failed",
        }
        and getattr(database, "query", None) is None
    ):
        issues.append(
            _event_issue(
                "missing_database_query",
                f"{event_kind} events require database.query.",
                "error",
                event,
                index,
                "database.query",
            )
        )

    if (
        event_kind == "db.query.failed"
        and getattr(event, "error", None) is None
        and getattr(database, "query", None) is None
        and not _status_indicates_failure(getattr(event, "status", None))
    ):
        issues.append(
            _event_issue(
                "weak_db_failure_signal",
                "Failed DB query events should include error details, query details, or a failure status.",
                "warning",
                event,
                index,
            )
        )

    return issues


def validate_otel_event(event: ThreadlineEvent, index: int) -> list[ValidationIssue]:
    otel = getattr(event, "otel", None)
    if otel is None or _has_text(getattr(otel, "trace_id", None)):
        return []

    return [
        _event_issue(
            "missing_otel_trace_id",
            "OTel trace_id is strongly recommended when otel details are present.",
            "warning",
            event,
            index,
            "otel.trace_id",
        )
    ]


def validate_parent_child_fields(
    event: ThreadlineEvent, index: int
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if _has_text(getattr(event, "parent_flow_id", None)) and not _has_text(
        getattr(event, "parent_operation_id", None)
    ):
        issues.append(
            _event_issue(
                "missing_parent_operation_id",
                "parent_operation_id is recommended when parent_flow_id is present.",
                "warning",
                event,
                index,
                "parent_operation_id",
            )
        )

    if _has_text(getattr(event, "parent_operation_id", None)) and not _has_text(
        getattr(event, "operation_id", None)
    ):
        issues.append(
            _event_issue(
                "missing_operation_id",
                "operation_id is recommended when parent_operation_id is present.",
                "warning",
                event,
                index,
                "operation_id",
            )
        )

    return issues


def validate_status(event: ThreadlineEvent, index: int) -> list[ValidationIssue]:
    status = _normalized_text(getattr(event, "status", None))
    if status is None or status in KNOWN_STATUSES:
        return []

    return [
        _event_issue(
            "unknown_status",
            f"Unknown event status: {getattr(event, 'status', None)}.",
            "warning",
            event,
            index,
            "status",
        )
    ]


def _batch_issue(
    code: str, message: str, severity: IssueSeverity, field: str | None = None
) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, severity=severity, field=field)


def _event_issue(
    code: str,
    message: str,
    severity: IssueSeverity,
    event: ThreadlineEvent,
    index: int,
    field: str | None = None,
) -> ValidationIssue:
    return ValidationIssue(
        code=code,
        message=message,
        severity=severity,
        event_id=_event_id(event),
        event_index=index,
        field=field,
    )


def _result_from_issues(issues: list[ValidationIssue]) -> ValidationResult:
    errors = [issue for issue in issues if issue.severity == "error"]
    warnings = [issue for issue in issues if issue.severity == "warning"]
    return ValidationResult(valid=not errors, errors=errors, warnings=warnings)


def _event_id(event: ThreadlineEvent) -> str | None:
    event_id = getattr(event, "event_id", None)
    if not _has_text(event_id):
        return None
    return str(event_id).strip()


def _has_http_status_code(event: ThreadlineEvent) -> bool:
    metadata = _as_mapping(getattr(event, "metadata", None))
    if _has_value(metadata.get("status_code")):
        return True

    otel = getattr(event, "otel", None)
    request_span = getattr(otel, "request_span", None) if otel is not None else None
    attributes = _as_mapping(getattr(request_span, "attributes", None))
    return _has_value(attributes.get("http.response.status_code"))


def _mapping_has_details(value: Any) -> bool:
    return bool(_as_mapping(value))


def _as_mapping(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    return {}


def _status_indicates_failure(value: Any) -> bool:
    status = _normalized_text(value)
    return status in FAILURE_STATUSES


def _normalized_text(value: Any) -> str | None:
    if not _has_text(value):
        return None
    return str(value).strip().lower()


def _has_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True
