from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest

from app.features.debug_context.builder import (
    DebugContextBuilder,
    DebugContextIdentityMismatchError,
)
from app.features.debug_context.contracts import RelevantSourceSymbol
from app.features.flow_diagnostics.schemas import FlowDiagnosticReport
from app.features.flow_reconstruction.models import ReconstructedFlowCase

CASE_ID = UUID("00000000-0000-0000-0000-000000000101")
PROJECT_ID = UUID("00000000-0000-0000-0000-000000000102")
SOURCE_VERSION_KEY = UUID("00000000-0000-0000-0000-000000000103")
REPORT_ID = UUID("00000000-0000-0000-0000-000000000104")
BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)


def _timeline_event(
    event_id: str,
    offset: int,
    *,
    operation_id: str | None = None,
    parent_operation_id: str | None = None,
    has_error: bool = False,
    is_terminal: bool = False,
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "event_kind": f"event.{event_id}",
        "event_family": "operation",
        "event_phase": "completed",
        "status": "failed" if has_error else "completed",
        "timestamp": (BASE_TIME + timedelta(seconds=offset)).isoformat(),
        "operation_id": operation_id,
        "parent_operation_id": parent_operation_id,
        "has_error": has_error,
        "is_terminal": is_terminal,
        "duration_ms": float(offset),
    }


def _case_file(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "case": {
            "project_id": str(PROJECT_ID),
            "flow_id": "flow-1",
            "reconstruction_version": 1,
        },
        "source_version": {
            "source_version_key": str(SOURCE_VERSION_KEY),
            "source_event_id": "terminal",
            "selection_rule": "terminal_keyed_event",
        },
        "request": {},
        "timeline": [],
        "operations": [],
        "db": {
            "query_count": None,
            "duration_ms": None,
        },
        "errors": [],
        "evidence": {
            "event_count": 0,
            "event_ids": [],
            "evidence_hash": "a" * 64,
        },
    }
    values.update(overrides)
    return values


def _case(
    *,
    case_file: dict[str, Any] | None = None,
    **overrides: Any,
) -> ReconstructedFlowCase:
    values: dict[str, Any] = {
        "id": CASE_ID,
        "project_id": PROJECT_ID,
        "flow_id": "flow-1",
        "service_name": "orders-api",
        "source_version_key": SOURCE_VERSION_KEY,
        "environment": "test",
        "terminal_state": "completed",
        "started_at": BASE_TIME,
        "completed_at": BASE_TIME + timedelta(seconds=5),
        "duration_ms": 5000,
        "http_method": "POST",
        "http_route": "/orders",
        "http_status_code": 500,
        "has_error": True,
        "error_count": 1,
        "db_query_count": None,
        "db_duration_ms": None,
        "reconstruction_version": 1,
        "evidence_hash": "a" * 64,
        "case_file": case_file or _case_file(),
    }
    values.update(overrides)
    return cast(ReconstructedFlowCase, SimpleNamespace(**values))


def _report(
    references: list[dict[str, Any]] | None = None,
    **overrides: Any,
) -> FlowDiagnosticReport:
    references = references or []
    has_item = bool(references)
    values: dict[str, Any] = {
        "reconstructed_flow_case_id": CASE_ID,
        "project_id": PROJECT_ID,
        "flow_id": "flow-1",
        "reconstruction_version": 1,
        "diagnostic_ruleset_version": 1,
        "evidence_hash": "a" * 64,
        "availability": [],
        "summary": {
            "result": "issues_detected" if has_item else "no_issues_detected",
            "coverage": "complete",
            "highest_severity": "warning" if has_item else None,
            "finding_count": 1 if has_item else 0,
            "observation_count": 0,
            "context_gap_count": 0,
        },
        "items": (
            [
                {
                    "item_id": "test:item",
                    "kind": "finding",
                    "rule_id": "test.rule",
                    "rule_version": 1,
                    "severity": "warning",
                    "title": "Test diagnostic",
                    "description": "Diagnostic backed by explicit evidence.",
                    "evidence_references": references,
                }
            ]
            if has_item
            else []
        ),
    }
    values.update(overrides)
    return FlowDiagnosticReport.model_validate(values)


def _builder(
    *,
    reconstructed_case: ReconstructedFlowCase | None = None,
    report: FlowDiagnosticReport | None = None,
    symbols: list[RelevantSourceSymbol] | None = None,
) -> DebugContextBuilder:
    return DebugContextBuilder(
        reconstructed_case=reconstructed_case or _case(),
        diagnostic_report_id=REPORT_ID,
        diagnostic_report=report or _report(),
        relevant_source_symbols=symbols or [],
    )


@pytest.mark.parametrize(
    ("case_overrides", "report_overrides", "mismatched_field"),
    [
        (
            {"project_id": UUID("00000000-0000-0000-0000-000000000999")},
            {},
            "project_id",
        ),
        ({"flow_id": "another-flow"}, {}, "flow_id"),
        (
            {"id": UUID("00000000-0000-0000-0000-000000000998")},
            {},
            "reconstructed_flow_case_id",
        ),
        ({"reconstruction_version": 2}, {}, "reconstruction_version"),
        ({"evidence_hash": "b" * 64}, {}, "evidence_hash"),
    ],
)
def test_build_rejects_mismatched_case_and_report(
    case_overrides: dict[str, Any],
    report_overrides: dict[str, Any],
    mismatched_field: str,
) -> None:
    builder = _builder(
        reconstructed_case=_case(**case_overrides),
        report=_report(**report_overrides),
    )

    with pytest.raises(DebugContextIdentityMismatchError, match=mismatched_field):
        builder.build()


def test_empty_diagnostics_have_no_explicit_event_or_operation_references() -> None:
    builder = _builder(report=_report())

    assert builder._collect_referenced_event_ids() == set()
    assert builder._collect_referenced_operation_ids() == set()


def test_select_events_includes_references_and_required_context_in_timeline_order() -> (
    None
):
    timeline = [
        _timeline_event("request-start", 0, operation_id="root"),
        _timeline_event("unrelated", 1, operation_id="unrelated"),
        _timeline_event(str(CASE_ID), 1, operation_id="unrelated"),
        _timeline_event("database-event", 2, operation_id="database"),
        _timeline_event("referenced", 3, operation_id="child"),
        _timeline_event(
            "error-event",
            4,
            operation_id="child",
            has_error=True,
        ),
        _timeline_event(
            "terminal",
            5,
            operation_id="root",
            is_terminal=True,
        ),
    ]
    case_file = _case_file(
        request={
            "start_event_id": "request-start",
            "completion_event_id": "terminal",
        },
        timeline=timeline,
        errors=[
            {
                "event_id": "error-event",
                "error_type": "RuntimeError",
                "error_message": "order failed",
                "traceback": (
                    "Traceback (most recent call last):\n"
                    '  File "/srv/orders/app/api/orders.py", line 48, '
                    "in create_order\n"
                    "RuntimeError: order failed\n"
                ),
                "source_locations": [
                    {
                        "event_id": "error-event",
                        "file_path": "/srv/orders/app/api/orders.py",
                        "line_number": 48,
                        "function_name": "create_order",
                        "exception_type": "RuntimeError",
                        "exception_message": "order failed",
                        "evidence_source": "python_traceback",
                        "line_semantics": "executed_line",
                        "frame_index": 0,
                        "is_application_frame": True,
                        "is_http_entrypoint": True,
                        "is_exception_origin": True,
                    }
                ],
            }
        ],
    )
    report = _report(
        references=[
            {
                "evidence_type": "runtime_event",
                "record_id": "referenced",
            },
            {
                "evidence_type": "database_insight",
                "record_id": "database-event",
                "path": "raw_event.database.insights[0]",
            },
            {
                "evidence_type": "reconstructed_case",
                "record_id": str(CASE_ID),
            },
        ]
    )

    context = _builder(
        reconstructed_case=_case(case_file=case_file),
        report=report,
    ).build()

    assert [event.event_id for event in context.events] == [
        "request-start",
        "database-event",
        "referenced",
        "error-event",
        "terminal",
    ]
    error_event = next(
        event for event in context.events if event.event_id == "error-event"
    )
    assert error_event.is_error is True
    assert error_event.error_type == "RuntimeError"
    assert error_event.error_message == "order failed"
    assert error_event.traceback is not None
    assert len(error_event.source_locations) == 1
    assert error_event.source_locations[0].event_id == "error-event"
    assert error_event.source_locations[0].file_path == (
        "/srv/orders/app/api/orders.py"
    )
    assert error_event.source_locations[0].line_number == 48
    assert error_event.source_locations[0].is_exception_origin is True


def _operation_tree() -> list[dict[str, Any]]:
    return [
        {
            "operation_id": "root",
            "parent_operation_id": None,
            "event_ids": ["root-start", "root-complete"],
            "event_kinds": ["operation.started", "operation.completed"],
            "event_count": 2,
            "started_at": BASE_TIME.isoformat(),
            "completed_at": (BASE_TIME + timedelta(seconds=5)).isoformat(),
            "status": "completed",
            "error_count": 0,
            "children": [
                {
                    "operation_id": "child",
                    "parent_operation_id": "root",
                    "event_ids": ["child-event", "child-unselected"],
                    "event_kinds": ["operation.event"],
                    "event_count": 2,
                    "started_at": (BASE_TIME + timedelta(seconds=1)).isoformat(),
                    "completed_at": (BASE_TIME + timedelta(seconds=3)).isoformat(),
                    "status": "completed",
                    "error_count": 0,
                    "children": [
                        {
                            "operation_id": "grandchild",
                            "parent_operation_id": "child",
                            "event_ids": ["grandchild-event"],
                            "event_kinds": ["operation.event"],
                            "event_count": 1,
                            "started_at": (
                                BASE_TIME + timedelta(seconds=2)
                            ).isoformat(),
                            "completed_at": (
                                BASE_TIME + timedelta(seconds=2)
                            ).isoformat(),
                            "status": "completed",
                            "error_count": 0,
                            "children": [],
                        }
                    ],
                }
            ],
        },
        {
            "operation_id": "other-root",
            "parent_operation_id": None,
            "event_ids": ["other-event"],
            "event_kinds": ["operation.event"],
            "event_count": 1,
            "started_at": (BASE_TIME + timedelta(seconds=4)).isoformat(),
            "completed_at": (BASE_TIME + timedelta(seconds=4)).isoformat(),
            "status": "completed",
            "error_count": 0,
            "children": [],
        },
    ]


def test_select_operations_includes_explicitly_referenced_operation() -> None:
    case_file = _case_file(operations=_operation_tree())
    report = _report(
        references=[
            {
                "evidence_type": "operation",
                "record_id": "child",
            }
        ]
    )

    context = _builder(
        reconstructed_case=_case(case_file=case_file),
        report=report,
    ).build()

    assert [operation.operation_id for operation in context.operations] == [
        "root",
        "child",
    ]
    assert context.operations[1].event_ids == []
    assert context.operations[1].event_count == 2
    assert context.operations[1].kinds == ["operation.event"]


def test_select_operations_includes_operations_containing_selected_events() -> None:
    case_file = _case_file(
        timeline=[
            _timeline_event(
                "child-event",
                1,
                operation_id="child",
                parent_operation_id="root",
            )
        ],
        operations=_operation_tree(),
    )
    report = _report(
        references=[
            {
                "evidence_type": "runtime_event",
                "record_id": "child-event",
            }
        ]
    )

    context = _builder(
        reconstructed_case=_case(case_file=case_file),
        report=report,
    ).build()

    assert [operation.operation_id for operation in context.operations] == [
        "root",
        "child",
    ]
    assert context.operations[1].event_ids == ["child-event"]


def test_select_operations_includes_all_required_ancestors_in_tree_order() -> None:
    case_file = _case_file(operations=_operation_tree())
    report = _report(
        references=[
            {
                "evidence_type": "operation",
                "record_id": "grandchild",
            },
            {
                "evidence_type": "operation",
                "record_id": "other-root",
            },
        ]
    )

    context = _builder(
        reconstructed_case=_case(case_file=case_file),
        report=report,
    ).build()

    assert [operation.operation_id for operation in context.operations] == [
        "root",
        "child",
        "grandchild",
        "other-root",
    ]
    assert context.operations[1].parent_operation_id == "root"
    assert context.operations[2].parent_operation_id == "child"


def _symbol(
    symbol_id: str,
    *,
    relative_path: str,
    start_line: int | None,
    end_line: int | None,
    qualified_name: str | None,
    name: str = "handler",
    relevance_origin: str = "semantic_retrieval",
) -> RelevantSourceSymbol:
    return RelevantSourceSymbol.model_validate(
        {
            "symbol_id": symbol_id,
            "source_file_id": "00000000-0000-0000-0000-000000000201",
            "relative_path": relative_path,
            "symbol_type": "function",
            "name": name,
            "qualified_name": qualified_name,
            "start_line": start_line,
            "end_line": end_line,
            "relevance_origin": relevance_origin,
        }
    )


def test_source_symbols_are_deduplicated_and_ordered_deterministically() -> None:
    first_id = "00000000-0000-0000-0000-000000000301"
    symbols = [
        _symbol(
            "00000000-0000-0000-0000-000000000304",
            relative_path="b.py",
            start_line=1,
            end_line=2,
            qualified_name="b.handler",
        ),
        _symbol(
            "00000000-0000-0000-0000-000000000303",
            relative_path="a.py",
            start_line=None,
            end_line=None,
            qualified_name=None,
        ),
        _symbol(
            first_id,
            relative_path="a.py",
            start_line=10,
            end_line=20,
            qualified_name="a.first",
            relevance_origin="case_source_link",
        ),
        _symbol(
            "00000000-0000-0000-0000-000000000302",
            relative_path="a.py",
            start_line=10,
            end_line=20,
            qualified_name="a.second",
        ),
        _symbol(
            "00000000-0000-0000-0000-000000000305",
            relative_path="a.py",
            start_line=10,
            end_line=None,
            qualified_name="a.no_end",
        ),
        _symbol(
            first_id,
            relative_path="z.py",
            start_line=999,
            end_line=999,
            qualified_name="duplicate.loses",
        ),
    ]

    context = _builder(symbols=symbols).build()

    assert [str(symbol.symbol_id) for symbol in context.relevant_source_symbols] == [
        first_id,
        "00000000-0000-0000-0000-000000000302",
        "00000000-0000-0000-0000-000000000305",
        "00000000-0000-0000-0000-000000000303",
        "00000000-0000-0000-0000-000000000304",
    ]
    assert context.relevant_source_symbols[0].relevance_origin == "case_source_link"


def test_flow_summary_projects_persisted_case_and_source_version_values() -> None:
    context = _builder().build()

    assert context.flow.service_name == "orders-api"
    assert context.flow.http_status_code == 500
    assert context.flow.db_query_count is None
    assert context.flow.source_version_key == SOURCE_VERSION_KEY
    assert context.flow.source_version_event_id == "terminal"
    assert context.flow.source_version_selection_rule == "terminal_keyed_event"
