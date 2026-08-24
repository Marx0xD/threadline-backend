from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.features.flow_diagnostics.identity import DIAGNOSTIC_RULESET_VERSION
from app.features.flow_diagnostics.rules.database import (
    evaluate_failed_database_operation,
    evaluate_n_plus_one_candidate,
    evaluate_repeated_query,
    evaluate_slow_query,
)
from app.features.flow_diagnostics.rules.errors import evaluate_captured_exception
from app.features.flow_diagnostics.rules.flows import evaluate_incomplete_flow
from app.features.flow_diagnostics.rules.http import (
    evaluate_error_success_status_mismatch,
    evaluate_failed_http_completion,
    evaluate_missing_request_completion,
)
from app.features.flow_diagnostics.rules.operations import (
    evaluate_failed_operation,
    evaluate_missing_operation_completion,
    evaluate_orphaned_operation,
    evaluate_parent_child_status_mismatch,
)
from app.features.flow_diagnostics.schemas import FlowDiagnosticItem


@dataclass(frozen=True)
class DiagnosticEvaluationContext:
    """Already-loaded evidence supplied to the complete diagnostic ruleset."""

    reconstructed_flow_case_id: UUID
    reconstruction_version: int
    terminal_state: str

    request: dict[str, Any] | None
    timeline: list[dict[str, Any]] | None
    operations: list[dict[str, Any]] | None
    errors: list[dict[str, Any]] | None
    database: dict[str, Any] | None

    http_status_code: int | None
    runtime_events: list[dict[str, Any]] | None


@dataclass(frozen=True)
class DiagnosticRuleEvaluationResult:
    """Authoritative result of evaluating one diagnostic ruleset."""

    diagnostic_ruleset_version: int
    items: tuple[FlowDiagnosticItem, ...]
    evaluated_rule_ids: tuple[str, ...]
    unavailable_rule_ids: tuple[str, ...]


def _walk_operations(
    operations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return persisted operations in stable, depth-first reconstruction order."""
    ordered: list[dict[str, Any]] = []

    def visit(operation: dict[str, Any]) -> None:
        ordered.append(operation)
        for child in operation.get("children") or []:
            visit(child)

    for operation in operations:
        visit(operation)
    return ordered


def _parent_child_pairs(
    operations: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Return only parent-child relationships materialized in the persisted tree."""
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def visit(parent: dict[str, Any]) -> None:
        for child in parent.get("children") or []:
            pairs.append((parent, child))
            visit(child)

    for operation in operations:
        visit(operation)
    return pairs


class DiagnosticRuleEvaluator:
    """Authoritative, deterministic interface for executing all diagnostic rules."""

    def evaluate(
        self,
        *,
        context: DiagnosticEvaluationContext,
    ) -> DiagnosticRuleEvaluationResult:
        items: list[FlowDiagnosticItem] = []
        evaluated_rule_ids: list[str] = []
        unavailable_rule_ids: list[str] = []

        def record(
            rule_id: str,
            *,
            available: bool,
            emitted: FlowDiagnosticItem | list[FlowDiagnosticItem] | None = None,
        ) -> None:
            if not available:
                unavailable_rule_ids.append(rule_id)
                return
            evaluated_rule_ids.append(rule_id)
            if isinstance(emitted, list):
                items.extend(emitted)
            elif emitted is not None:
                items.append(emitted)

        request = context.request
        timeline = context.timeline
        operations = context.operations
        errors = context.errors
        database = context.database
        runtime_events = context.runtime_events

        # Explicit sequence follows the diagnostic catalog order.
        http_failed_available = request is not None and timeline is not None
        record(
            "http.failed_completion",
            available=http_failed_available,
            emitted=(
                evaluate_failed_http_completion(
                    request=request,
                    timeline=timeline,
                    http_status_code=context.http_status_code,
                )
                if http_failed_available
                else None
            ),
        )

        flow_available = (
            context.reconstructed_flow_case_id is not None
            and context.terminal_state is not None
        )
        record(
            "flow.incomplete",
            available=flow_available,
            emitted=(
                evaluate_incomplete_flow(
                    reconstructed_flow_case_id=str(context.reconstructed_flow_case_id),
                    terminal_state=context.terminal_state,
                )
                if flow_available
                else None
            ),
        )

        request_available = request is not None
        record(
            "http.missing_request_completion",
            available=request_available,
            emitted=(
                evaluate_missing_request_completion(request=request)
                if request_available
                else None
            ),
        )

        errors_available = errors is not None
        record(
            "error.captured_exception",
            available=errors_available,
            emitted=(
                evaluate_captured_exception(errors=errors) if errors_available else None
            ),
        )

        operation_timeline_available = operations is not None and timeline is not None
        ordered_operations = (
            _walk_operations(operations) if operations is not None else []
        )
        failed_operation_items = (
            [
                item
                for operation in ordered_operations
                if (
                    item := evaluate_failed_operation(
                        operation=operation, timeline=timeline
                    )
                )
                is not None
            ]
            if operation_timeline_available
            else None
        )
        record(
            "operation.failed",
            available=operation_timeline_available,
            emitted=failed_operation_items,
        )

        mismatch_available = (
            request is not None
            and timeline is not None
            and errors is not None
            and context.http_status_code is not None
        )
        record(
            "http.error_success_status_mismatch",
            available=mismatch_available,
            emitted=(
                evaluate_error_success_status_mismatch(
                    request=request,
                    timeline=timeline,
                    errors=errors,
                    http_status_code=context.http_status_code,
                )
                if mismatch_available
                else None
            ),
        )

        parent_child_items = (
            [
                item
                for parent, child in _parent_child_pairs(operations)
                if (
                    item := evaluate_parent_child_status_mismatch(
                        parent_operation=parent,
                        child_operation=child,
                        timeline=timeline,
                    )
                )
                is not None
            ]
            if operation_timeline_available
            else None
        )
        record(
            "operation.parent_child_status_mismatch",
            available=operation_timeline_available,
            emitted=parent_child_items,
        )

        runtime_events_available = runtime_events is not None
        for rule_id, evaluator in (
            ("database.slow_query", evaluate_slow_query),
            ("database.repeated_query", evaluate_repeated_query),
            ("database.n_plus_one_candidate", evaluate_n_plus_one_candidate),
        ):
            record(
                rule_id,
                available=runtime_events_available,
                emitted=(
                    evaluator(runtime_events=runtime_events)
                    if runtime_events_available
                    else None
                ),
            )

        failed_database_available = timeline is not None and database is not None
        record(
            "database.failed_operation",
            available=failed_database_available,
            emitted=(
                evaluate_failed_database_operation(timeline=timeline, database=database)
                if failed_database_available
                else None
            ),
        )

        missing_operation_items = (
            [
                item
                for operation in ordered_operations
                if (
                    item := evaluate_missing_operation_completion(
                        operation=operation,
                        timeline=timeline,
                    )
                )
                is not None
            ]
            if operation_timeline_available
            else None
        )
        record(
            "operation.missing_completion",
            available=operation_timeline_available,
            emitted=missing_operation_items,
        )

        orphan_available = (
            operations is not None and context.reconstruction_version is not None
        )
        orphan_items = (
            [
                item
                for operation in operations
                if (
                    item := evaluate_orphaned_operation(
                        operation=operation,
                        reconstruction_version=context.reconstruction_version,
                    )
                )
                is not None
            ]
            if orphan_available
            else None
        )
        record(
            "operation.orphaned",
            available=orphan_available,
            emitted=orphan_items,
        )

        return DiagnosticRuleEvaluationResult(
            diagnostic_ruleset_version=DIAGNOSTIC_RULESET_VERSION,
            items=tuple(items),
            evaluated_rule_ids=tuple(evaluated_rule_ids),
            unavailable_rule_ids=tuple(unavailable_rule_ids),
        )
