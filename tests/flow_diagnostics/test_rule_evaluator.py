from __future__ import annotations

from uuid import UUID

from app.features.flow_diagnostics.identity import DIAGNOSTIC_RULESET_VERSION
from app.features.flow_diagnostics.rules.evaluator import (
    DiagnosticEvaluationContext,
    DiagnosticRuleEvaluator,
)

CASE_ID = UUID("00000000-0000-0000-0000-000000000123")

CATALOG_ORDER = (
    "http.failed_completion",
    "flow.incomplete",
    "http.missing_request_completion",
    "error.captured_exception",
    "operation.failed",
    "http.error_success_status_mismatch",
    "operation.parent_child_status_mismatch",
    "database.slow_query",
    "database.repeated_query",
    "database.n_plus_one_candidate",
    "database.failed_operation",
    "operation.missing_completion",
    "operation.orphaned",
)


def _context(**overrides):
    values = {
        "reconstructed_flow_case_id": CASE_ID,
        "reconstruction_version": 1,
        "terminal_state": "completed",
        "request": {},
        "timeline": [],
        "operations": [],
        "errors": [],
        "database": {},
        "http_status_code": 200,
        "runtime_events": [],
    }
    values.update(overrides)
    return DiagnosticEvaluationContext(**values)


def _event(event_id: str, operation_id: str, phase: str):
    return {
        "event_id": event_id,
        "operation_id": operation_id,
        "event_phase": phase,
        "is_terminal": phase in {"completed", "failed", "dropped"},
    }


def test_empty_available_evidence_evaluates_all_rules_in_catalog_order() -> None:
    result = DiagnosticRuleEvaluator().evaluate(context=_context())

    assert result.diagnostic_ruleset_version == DIAGNOSTIC_RULESET_VERSION
    assert result.items == ()
    assert result.evaluated_rule_ids == CATALOG_ORDER
    assert result.unavailable_rule_ids == ()


def test_availability_is_independent_per_rule() -> None:
    result = DiagnosticRuleEvaluator().evaluate(
        context=_context(
            request={"start_event_id": "request-start"},
            timeline=None,
            errors=None,
            database=None,
            runtime_events=None,
        )
    )

    assert "http.missing_request_completion" in result.evaluated_rule_ids
    assert "flow.incomplete" in result.evaluated_rule_ids
    assert "operation.orphaned" in result.evaluated_rule_ids
    assert "http.failed_completion" in result.unavailable_rule_ids
    assert "http.error_success_status_mismatch" in result.unavailable_rule_ids
    assert "error.captured_exception" in result.unavailable_rule_ids
    assert "operation.failed" in result.unavailable_rule_ids
    assert "database.failed_operation" in result.unavailable_rule_ids
    assert "database.slow_query" in result.unavailable_rule_ids
    assert [item.rule_id for item in result.items] == [
        "http.missing_request_completion"
    ]


def test_failed_http_completion_is_evaluable_without_http_status() -> None:
    result = DiagnosticRuleEvaluator().evaluate(
        context=_context(
            request={"completion_event_id": "request-end"},
            timeline=[
                {
                    "event_id": "request-end",
                    "event_phase": "failed",
                    "status": "error",
                }
            ],
            http_status_code=None,
        )
    )

    assert "http.failed_completion" in result.evaluated_rule_ids
    assert result.items[0].rule_id == "http.failed_completion"


def test_operation_rules_walk_children_but_orphan_rule_only_checks_roots() -> None:
    timeline = [
        _event("parent-end", "parent", "completed"),
        _event("child-end", "child", "failed"),
        _event("grandchild-start", "grandchild", "started"),
    ]
    operations = [
        {
            "operation_id": "parent",
            "parent_operation_id": None,
            "event_ids": ["parent-end"],
            "children": [
                {
                    "operation_id": "child",
                    "parent_operation_id": "parent",
                    "event_ids": ["child-end"],
                    "children": [
                        {
                            "operation_id": "grandchild",
                            "parent_operation_id": "child",
                            "event_ids": ["grandchild-start"],
                            "children": [],
                        }
                    ],
                }
            ],
        },
        {
            "operation_id": "orphan-root",
            "parent_operation_id": "missing-parent",
            "event_ids": [],
            "children": [],
        },
    ]

    result = DiagnosticRuleEvaluator().evaluate(
        context=_context(timeline=timeline, operations=operations)
    )

    operation_item_ids = [
        item.item_id for item in result.items if item.rule_id.startswith("operation.")
    ]
    assert operation_item_ids == [
        "operation.failed:child",
        "operation.parent_child_status_mismatch:parent:child",
        "operation.missing_completion:grandchild",
        "operation.orphaned:orphan-root",
    ]
    assert "operation.orphaned:child" not in operation_item_ids
    assert "operation.orphaned:grandchild" not in operation_item_ids


def test_all_database_and_error_evaluators_are_reachable() -> None:
    runtime_event = {
        "event_id": "db-event",
        "raw_event": {
            "database": {
                "insights": [
                    {"insight_type": "SLOW_QUERY", "severity": "WARNING"},
                    {"insight_type": "REPEATED_QUERY", "severity": "INFO"},
                    {
                        "insight_type": "POSSIBLE_N_PLUS_ONE",
                        "severity": "CRITICAL",
                    },
                ]
            }
        },
    }
    result = DiagnosticRuleEvaluator().evaluate(
        context=_context(
            errors=[
                {
                    "event_id": "error-event",
                    "error_type": "ValueError",
                    "error_message": "bad value",
                }
            ],
            timeline=[
                {
                    "event_id": "db-failed",
                    "event_family": "database",
                    "event_phase": "failed",
                }
            ],
            runtime_events=[runtime_event],
        )
    )

    assert [item.rule_id for item in result.items] == [
        "error.captured_exception",
        "database.slow_query",
        "database.repeated_query",
        "database.n_plus_one_candidate",
        "database.failed_operation",
    ]
