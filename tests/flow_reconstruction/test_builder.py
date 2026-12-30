import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.features.flow_reconstruction.builder import FlowCaseBuilder
from app.features.ingestion.models import RawRuntimeEvent

BASE_TIMESTAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _runtime_event(
    *,
    event_id: str,
    operation_id: str | None,
    parent_operation_id: str | None = None,
    event_timestamp: datetime = BASE_TIMESTAMP,
    event_kind: str = "operation.event",
    event_family: str = "operation",
    event_phase: str = "completed",
    status: str = "ok",
    has_error: bool = False,
    is_terminal: bool = False,
) -> RawRuntimeEvent:
    return RawRuntimeEvent(
        sdk_name="threadline-python",
        sdk_version="0.1.0",
        event_id=event_id,
        event_kind=event_kind,
        status=status,
        event_family=event_family,
        event_phase=event_phase,
        service_name="orders",
        environment="test",
        operation_id=operation_id,
        parent_operation_id=parent_operation_id,
        event_timestamp=event_timestamp,
        has_error=has_error,
        is_terminal=is_terminal,
        raw_event={},
        indexed_fields={},
        metadata_json={},
    )


def test_group_by_operation_id_groups_events_and_preserves_order() -> None:
    builder = FlowCaseBuilder()
    first_event = _runtime_event(
        event_id="event-1",
        operation_id="operation-1",
    )
    skipped_event = _runtime_event(
        event_id="event-skipped",
        operation_id=None,
    )
    second_event = _runtime_event(
        event_id="event-2",
        operation_id="operation-1",
        event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=1),
    )

    grouped_events = builder._group_by_operation_id(
        [first_event, skipped_event, second_event],
    )

    assert grouped_events == {"operation-1": [first_event, second_event]}


def test_get_parent_operation_id_returns_none_for_root_operation() -> None:
    builder = FlowCaseBuilder()

    parent_operation_id = builder._get_parent_operation_id(
        [
            _runtime_event(event_id="event-1", operation_id="root"),
            _runtime_event(event_id="event-2", operation_id="root"),
        ],
    )

    assert parent_operation_id is None


def test_get_parent_operation_id_returns_single_parent_for_child_operation() -> None:
    builder = FlowCaseBuilder()

    parent_operation_id = builder._get_parent_operation_id(
        [
            _runtime_event(
                event_id="event-1",
                operation_id="child",
                parent_operation_id="root",
            ),
            _runtime_event(
                event_id="event-2",
                operation_id="child",
                parent_operation_id="root",
            ),
        ],
    )

    assert parent_operation_id == "root"


def test_get_parent_operation_id_raises_for_conflicting_parent_ids() -> None:
    builder = FlowCaseBuilder()

    with pytest.raises(ValueError, match="Conflicting parent_operation_id"):
        builder._get_parent_operation_id(
            [
                _runtime_event(
                    event_id="event-1",
                    operation_id="child",
                    parent_operation_id="root-1",
                ),
                _runtime_event(
                    event_id="event-2",
                    operation_id="child",
                    parent_operation_id="root-2",
                ),
            ],
        )


def test_identify_relationships_maps_roots_and_children() -> None:
    builder = FlowCaseBuilder()
    root_event = _runtime_event(
        event_id="event-root",
        operation_id="root",
    )
    child_event = _runtime_event(
        event_id="event-child",
        operation_id="child",
        parent_operation_id="root",
    )

    relationships = builder._identify_relationships(
        builder._group_by_operation_id([root_event, child_event]),
    )

    assert relationships == {None: ["root"], "root": ["child"]}


def test_build_operations_returns_root_with_child_operation() -> None:
    builder = FlowCaseBuilder()

    child_event = _runtime_event(
        event_id="event-child",
        operation_id="operation-child",
        parent_operation_id="operation-root",
        event_timestamp=BASE_TIMESTAMP,
    )
    root_event = _runtime_event(
        event_id="event-root",
        operation_id="operation-root",
        event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=1),
    )

    operations = builder._build_operations([child_event, root_event])

    assert len(operations) == 1
    root_operation = operations[0]
    assert root_operation["operation_id"] == "operation-root"
    assert root_operation["children"] == [
        {
            "operation_id": "operation-child",
            "parent_operation_id": "operation-root",
            "event_ids": ["event-child"],
            "event_kinds": ["operation.event"],
            "event_count": 1,
            "started_at": BASE_TIMESTAMP.isoformat(),
            "completed_at": BASE_TIMESTAMP,
            "status": "ok",
            "has_error": False,
            "error_count": 0,
            "children": [],
        }
    ]


def test_build_operations_supports_grandchild_nesting() -> None:
    builder = FlowCaseBuilder()
    root_event = _runtime_event(
        event_id="event-root",
        operation_id="root",
    )
    child_event = _runtime_event(
        event_id="event-child",
        operation_id="child",
        parent_operation_id="root",
    )
    grandchild_event = _runtime_event(
        event_id="event-grandchild",
        operation_id="grandchild",
        parent_operation_id="child",
    )

    operations = builder._build_operations(
        [root_event, child_event, grandchild_event],
    )

    assert len(operations) == 1
    root_operation = operations[0]
    assert root_operation["operation_id"] == "root"
    assert [child["operation_id"] for child in root_operation["children"]] == ["child"]
    child_operation = root_operation["children"][0]
    assert [child["operation_id"] for child in child_operation["children"]] == [
        "grandchild"
    ]


def test_build_operations_preserves_multiple_event_ids_under_one_operation() -> None:
    builder = FlowCaseBuilder()
    first_event = _runtime_event(
        event_id="event-1",
        operation_id="root",
        event_kind="operation.started",
    )
    second_event = _runtime_event(
        event_id="event-2",
        operation_id="root",
        event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=1),
        event_kind="operation.completed",
    )

    operations = builder._build_operations([first_event, second_event])

    assert len(operations) == 1
    assert operations[0]["event_ids"] == ["event-1", "event-2"]
    assert operations[0]["event_kinds"] == [
        "operation.started",
        "operation.completed",
    ]
    assert operations[0]["event_count"] == 2


def test_build_operations_marks_operation_errors() -> None:
    builder = FlowCaseBuilder()
    first_event = _runtime_event(
        event_id="event-1",
        operation_id="root",
    )
    failed_event = _runtime_event(
        event_id="event-2",
        operation_id="root",
        event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=1),
        status="failed",
        has_error=True,
    )

    operations = builder._build_operations([first_event, failed_event])

    assert len(operations) == 1
    assert operations[0]["status"] == "failed"
    assert operations[0]["has_error"] is True
    assert operations[0]["error_count"] == 1


@pytest.mark.parametrize(
    ("terminal_event_kind", "terminal_phase", "expected_state"),
    [
        pytest.param(
            "http.request.failed",
            "failed",
            "failed",
            id="failed-request-then-completed-db-summary",
        ),
        pytest.param(
            "http.request.completed",
            "completed",
            "completed",
            id="completed-request-then-completed-db-summary",
        ),
        pytest.param(
            None,
            None,
            "incomplete",
            id="started-request-without-terminal-http-event",
        ),
    ],
)
def test_http_flow_and_operation_state_follow_http_request_outcome(
    terminal_event_kind: str | None,
    terminal_phase: str | None,
    expected_state: str,
) -> None:
    events = [
        _runtime_event(
            event_id="http-started",
            operation_id="request-operation",
            event_kind="http.request.started",
            event_family="http",
            event_phase="started",
            status="started",
        )
    ]
    if terminal_event_kind is not None and terminal_phase is not None:
        events.append(
            _runtime_event(
                event_id=f"http-{terminal_phase}",
                operation_id="request-operation",
                event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=1),
                event_kind=terminal_event_kind,
                event_family="http",
                event_phase=terminal_phase,
                status=terminal_phase,
                has_error=terminal_phase == "failed",
                is_terminal=True,
            )
        )
    events.append(
        _runtime_event(
            event_id="db-summary",
            operation_id="request-operation",
            event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=2),
            event_kind="db.summary.completed",
            event_family="database",
            event_phase="completed",
            status="completed",
            is_terminal=True,
        )
    )

    case_values = FlowCaseBuilder().build_case_values(
        project_id=uuid.UUID("00000000-0000-0000-0000-000000000123"),
        flow_id="http-flow",
        events=events,
    )

    assert case_values["terminal_state"] == expected_state
    assert case_values["case_file"]["operations"][0]["status"] == expected_state


def test_non_http_flow_still_uses_latest_terminal_event() -> None:
    events = [
        _runtime_event(
            event_id="database-failed",
            operation_id="database-operation",
            event_kind="db.query.failed",
            event_family="database",
            event_phase="failed",
            status="failed",
            has_error=True,
            is_terminal=True,
        ),
        _runtime_event(
            event_id="database-summary",
            operation_id="database-operation",
            event_timestamp=BASE_TIMESTAMP + timedelta(milliseconds=1),
            event_kind="db.summary.completed",
            event_family="database",
            event_phase="completed",
            status="completed",
            is_terminal=True,
        ),
    ]

    case_values = FlowCaseBuilder().build_case_values(
        project_id=uuid.UUID("00000000-0000-0000-0000-000000000123"),
        flow_id="database-flow",
        events=events,
    )

    assert case_values["terminal_state"] == "completed"
    assert case_values["case_file"]["operations"][0]["status"] == "completed"


def test_build_operations_returns_orphaned_child_operations_as_roots() -> None:
    builder = FlowCaseBuilder()
    orphaned_child_event = _runtime_event(
        event_id="event-child",
        operation_id="child",
        parent_operation_id="missing-parent",
    )

    operations = builder._build_operations([orphaned_child_event])

    assert len(operations) == 1
    assert operations[0]["operation_id"] == "child"
    assert operations[0]["parent_operation_id"] == "missing-parent"


def test_build_case_values_serializes_case_file_datetimes_to_iso_strings() -> None:
    builder = FlowCaseBuilder()
    started_event = _runtime_event(
        event_id="event-started",
        operation_id="operation-1",
        event_kind="http.request.started",
    )
    started_event.event_family = "http"
    started_event.event_phase = "started"
    started_event.http_method = "POST"
    started_event.route = "/orders"

    completed_timestamp = BASE_TIMESTAMP + timedelta(milliseconds=125)
    completed_event = _runtime_event(
        event_id="event-completed",
        operation_id="operation-1",
        event_timestamp=completed_timestamp,
        event_kind="http.request.completed",
        status="completed",
    )
    completed_event.event_family = "http"
    completed_event.event_phase = "completed"
    completed_event.is_terminal = True
    completed_event.duration_ms = 125.0
    completed_event.http_method = "POST"
    completed_event.route = "/orders"
    completed_event.http_status_code = 200

    case_values = builder.build_case_values(
        project_id=uuid.UUID("00000000-0000-0000-0000-000000000123"),
        flow_id="flow_123",
        events=[started_event, completed_event],
    )

    assert case_values["started_at"] == BASE_TIMESTAMP
    assert case_values["completed_at"] == completed_timestamp
    assert case_values["source_version_key"] is None

    case_file = case_values["case_file"]
    assert case_file["case"]["project_id"] == "00000000-0000-0000-0000-000000000123"
    assert case_file["request"]["started_at"] == BASE_TIMESTAMP.isoformat()
    assert case_file["request"]["completed_at"] == completed_timestamp.isoformat()
    assert case_file["timeline"][0]["timestamp"] == BASE_TIMESTAMP.isoformat()
    assert case_file["operations"][0]["completed_at"] == completed_timestamp.isoformat()
    assert (
        case_file["evidence"]["last_event_timestamp"] == completed_timestamp.isoformat()
    )
    json.dumps(case_file)


def test_build_errors_preserves_traceback_and_extracts_source_locations() -> None:
    traceback_text = """Traceback (most recent call last):
  File "/srv/orders/.venv/lib/python3.12/site-packages/starlette/routing.py", line 75, in app
    await response(scope, receive, send)
  File "/srv/orders/app/api/orders.py", line 48, in create_order
    total = calculate_discount(order)
  File "/srv/orders/app/services/pricing.py", line 19, in calculate_discount
    return total * 0.10
TypeError: unsupported operand type(s)
"""
    failed_event = _runtime_event(
        event_id="event-failed",
        operation_id="op-http",
        event_kind="http.request.failed",
        status="failed",
        has_error=True,
    )
    failed_event.error_type = "TypeError"
    failed_event.error_message = "unsupported operand type(s)"
    failed_event.raw_event = {
        "error": {
            "type": failed_event.error_type,
            "message": failed_event.error_message,
            "stack": traceback_text,
        },
        "otel": {
            "spans": [
                {
                    "attributes": {
                        "threadline.span.kind": "user.function",
                        "threadline.auto_trace": True,
                        "code.filepath": "/srv/orders/app/api/orders.py",
                        "code.lineno": 35,
                        "code.function": "create_order",
                    },
                    "operation_id": "op-entrypoint",
                    "parent_operation_id": "op-http",
                },
                {
                    "attributes": {
                        "threadline.span.kind": "user.function",
                        "threadline.auto_trace": True,
                        "code.filepath": "/srv/orders/app/services/pricing.py",
                        "code.lineno": 12,
                        "code.function": "calculate_discount",
                    },
                    "operation_id": "op-pricing",
                    "parent_operation_id": "op-entrypoint",
                },
            ]
        },
    }

    errors = FlowCaseBuilder()._build_errors([failed_event])

    assert len(errors) == 1
    error = errors[0]
    assert error["traceback"] == traceback_text

    traceback_locations = [
        location
        for location in error["source_locations"]
        if location["evidence_source"] == "python_traceback"
    ]
    assert [
        (
            location["file_path"],
            location["line_number"],
            location["function_name"],
        )
        for location in traceback_locations
    ] == [
        ("/srv/orders/app/api/orders.py", 48, "create_order"),
        (
            "/srv/orders/app/services/pricing.py",
            19,
            "calculate_discount",
        ),
    ]
    assert traceback_locations[0]["is_http_entrypoint"] is True
    assert traceback_locations[0]["is_exception_origin"] is False
    assert traceback_locations[1]["is_exception_origin"] is True
    assert all(
        location["event_id"] == "event-failed"
        and location["exception_type"] == "TypeError"
        and location["exception_message"] == "unsupported operand type(s)"
        for location in traceback_locations
    )

    function_locations = [
        location
        for location in error["source_locations"]
        if location["evidence_source"] == "otel_function_span"
    ]
    assert [location["line_number"] for location in function_locations] == [35, 12]
    assert all(
        location["line_semantics"] == "function_definition"
        and location["is_exception_origin"] is False
        for location in function_locations
    )
