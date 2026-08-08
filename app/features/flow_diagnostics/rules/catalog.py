from features.flow_diagnostics.rules.rules import (
    DiagnosticRule,
    EmissionScope,
    SeverityPolicy,
)

from app.features.flow_diagnostics.enums import (
    DiagnosticItemKind,
    DiagnosticSeverity,
)

DIAGNOSTIC_RULES: tuple[DiagnosticRule, ...] = (
    DiagnosticRule(
        rule_id="http.failed_completion",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.REQUEST,
        severity_policy=SeverityPolicy.HTTP_STATUS,
        default_severity=DiagnosticSeverity.ERROR,
        required_inputs=(
            "case_file.request.completion_event_id",
            "case_file.timeline",
            "http_status_code",
        ),
        trigger=(
            "Selected HTTP completion has event_phase=failed, "
            "status=failed/error, or http_status_code >= 400."
        ),
        non_triggers=(
            "Do not use global terminal_state.",
            "Do not treat HTTP 2xx or 3xx as failed solely because the event completed.",
        ),
    ),
    DiagnosticRule(
        rule_id="flow.incomplete",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.CASE,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=("terminal_state",),
        trigger="terminal_state == incomplete.",
        non_triggers=(
            "Do not classify the flow as timed out, crashed, or permanently incomplete.",
        ),
    ),
    DiagnosticRule(
        rule_id="http.missing_request_completion",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.REQUEST,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=(
            "case_file.request.start_event_id",
            "case_file.request.completion_event_id",
        ),
        trigger=(
            "Request start_event_id is present and completion_event_id is absent."
        ),
        non_triggers=(
            "Do not require terminal_state=incomplete.",
            "Do not classify the request as timed out.",
        ),
    ),
    DiagnosticRule(
        rule_id="error.captured_exception",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.EVENT,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=(
            "case_file.errors[].event_id",
            "case_file.errors[].error_type",
            "case_file.errors[].error_message",
        ),
        trigger=(
            "An error entry contains explicit non-null error_type and error_message."
        ),
        non_triggers=(
            "Do not trigger from has_error alone.",
            "Do not classify the exception as handled or unhandled.",
        ),
    ),
    DiagnosticRule(
        rule_id="operation.failed",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.OPERATION,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.ERROR,
        required_inputs=(
            "case_file.operations[].operation_id",
            "case_file.operations[].event_ids",
            "case_file.timeline",
        ),
        trigger=(
            "The latest terminal event belonging to the persisted operation "
            "has event_phase=failed."
        ),
        non_triggers=(
            "Do not regroup raw runtime events.",
            "Do not trigger solely because an earlier event in the operation failed.",
        ),
    ),
    DiagnosticRule(
        rule_id="http.error_success_status_mismatch",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.REQUEST,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=(
            "case_file.request.completion_event_id",
            "case_file.errors",
            "http_status_code",
        ),
        trigger=(
            "The selected HTTP completion event contains explicit error evidence "
            "and has an HTTP status code between 200 and 399."
        ),
        non_triggers=(
            "Do not use event_phase=completed as proof of success.",
            "Do not use case-wide has_error with an unrelated successful request.",
        ),
    ),
    DiagnosticRule(
        rule_id="operation.parent_child_status_mismatch",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.OPERATION_PAIR,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=(
            "case_file.operations",
            "case_file.timeline",
        ),
        trigger=(
            "A persisted child operation terminates failed while its persisted "
            "parent operation terminates completed."
        ),
        non_triggers=(
            "Do not trigger for child completed / parent failed.",
            "Do not trigger for missing parents.",
            "Do not claim the mismatch is necessarily incorrect application behavior.",
        ),
    ),
    DiagnosticRule(
        rule_id="database.slow_query",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.DATABASE_INSIGHT,
        severity_policy=SeverityPolicy.SDK,
        default_severity=None,
        required_inputs=(
            "raw_runtime_event.raw_event.database.insights",
            "raw_runtime_event.raw_event.database.summary.insights",
            "raw_runtime_event.raw_event.database.scope.insights",
        ),
        trigger="SDK database insight has insight_type=SLOW_QUERY.",
        non_triggers=("Do not derive a slow-query threshold in the backend.",),
    ),
    DiagnosticRule(
        rule_id="database.repeated_query",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.DATABASE_INSIGHT,
        severity_policy=SeverityPolicy.SDK,
        default_severity=None,
        required_inputs=(
            "raw_runtime_event.raw_event.database.insights",
            "raw_runtime_event.raw_event.database.summary.insights",
            "raw_runtime_event.raw_event.database.scope.insights",
        ),
        trigger="SDK database insight has insight_type=REPEATED_QUERY.",
        non_triggers=(
            "Do not recompute repetition from query counts or fingerprints.",
        ),
    ),
    DiagnosticRule(
        rule_id="database.n_plus_one_candidate",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.DATABASE_INSIGHT,
        severity_policy=SeverityPolicy.SDK,
        default_severity=None,
        required_inputs=(
            "raw_runtime_event.raw_event.database.insights",
            "raw_runtime_event.raw_event.database.summary.insights",
            "raw_runtime_event.raw_event.database.scope.insights",
        ),
        trigger="SDK database insight has insight_type=POSSIBLE_N_PLUS_ONE.",
        non_triggers=("Do not derive N+1 behavior independently in the backend.",),
    ),
    DiagnosticRule(
        rule_id="database.failed_operation",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.EVENT,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.ERROR,
        required_inputs=(
            "case_file.timeline",
            "case_file.errors",
            "case_file.db.failed_query_count",
        ),
        trigger=(
            "An explicit failed database event exists. "
            "If no explicit failed DB event exists, emit one aggregate finding "
            "when case_file.db.failed_query_count > 0."
        ),
        non_triggers=(
            "Do not emit the aggregate fallback when explicit failed DB events exist.",
            "Do not infer the cause of the database failure.",
        ),
    ),
    DiagnosticRule(
        rule_id="operation.missing_completion",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.OPERATION,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=(
            "case_file.operations[].operation_id",
            "case_file.operations[].event_ids",
            "case_file.timeline",
        ),
        trigger=(
            "A persisted operation contains at least one started event and no "
            "completed, failed, or dropped terminal event."
        ),
        non_triggers=(
            "Do not use operations[].completed_at as lifecycle completion evidence.",
            "Do not classify the operation as timed out or permanently hung.",
        ),
    ),
    DiagnosticRule(
        rule_id="operation.orphaned",
        rule_version=1,
        item_kind=DiagnosticItemKind.FINDING,
        emission_scope=EmissionScope.OPERATION,
        severity_policy=SeverityPolicy.FIXED,
        default_severity=DiagnosticSeverity.WARNING,
        required_inputs=(
            "reconstruction_version",
            "case_file.operations",
        ),
        trigger=(
            "For reconstruction_version=1, a top-level persisted operation has "
            "a non-null parent_operation_id."
        ),
        non_triggers=(
            "Do not recompute parent existence from raw runtime events.",
            "Do not apply this structural invariant to unknown reconstruction versions.",
        ),
    ),
)


DIAGNOSTIC_RULES_BY_ID: dict[str, DiagnosticRule] = {
    rule.rule_id: rule for rule in DIAGNOSTIC_RULES
}
