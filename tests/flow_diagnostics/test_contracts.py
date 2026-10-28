from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.features.flow_diagnostics.enums import (
    DiagnosticCoverage,
    DiagnosticEvidenceType,
    DiagnosticItemKind,
    DiagnosticResult,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.schemas import (
    DiagnosticEvidenceReference,
    DiagnosticSummary,
    FlowDiagnosticItem,
    FlowDiagnosticReport,
    PersistedFlowDiagnosticReport,
)

CASE_ID = UUID("00000000-0000-0000-0000-000000000123")
PROJECT_ID = UUID("00000000-0000-0000-0000-000000000456")
REPORT_ID = UUID("00000000-0000-0000-0000-000000000789")


def _evidence_reference(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "evidence_type": "reconstructed_case",
        "record_id": str(CASE_ID),
    }
    values.update(overrides)
    return values


def _diagnostic_item(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "item_id": "test-finding:v1:entity-1",
        "kind": "finding",
        "rule_id": "test_finding",
        "rule_version": 1,
        "severity": "error",
        "title": "Deterministic finding",
        "description": "The persisted evidence satisfies the test rule.",
        "evidence_references": [_evidence_reference()],
    }
    values.update(overrides)
    return values


def _summary(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "result": "issues_detected",
        "coverage": "complete",
        "highest_severity": "error",
        "finding_count": 1,
        "observation_count": 0,
        "context_gap_count": 0,
    }
    values.update(overrides)
    return values


def _report(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "reconstructed_flow_case_id": CASE_ID,
        "project_id": PROJECT_ID,
        "flow_id": "flow-123",
        "reconstruction_version": 1,
        "diagnostic_ruleset_version": 1,
        "evidence_hash": "a" * 64,
        "availability": [],
        "summary": _summary(),
        "items": [_diagnostic_item()],
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    ("enum_type", "expected_values"),
    [
        (
            DiagnosticItemKind,
            {"finding", "observation", "context_gap"},
        ),
        (
            DiagnosticSeverity,
            {"info", "warning", "error", "critical"},
        ),
        (
            DiagnosticResult,
            {"no_issues_detected", "issues_detected"},
        ),
        (
            DiagnosticCoverage,
            {"complete", "partial", "limited", "unavailable"},
        ),
        (
            DiagnosticEvidenceType,
            {
                "reconstructed_case",
                "runtime_event",
                "operation",
                "database_insight",
            },
        ),
    ],
)
def test_enum_values(enum_type: type, expected_values: set[str]) -> None:
    assert {member.value for member in enum_type} == expected_values


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("kind", "hypothesis"),
        ("severity", "severe"),
    ],
)
def test_invalid_item_enum_values_are_rejected(
    field_name: str,
    invalid_value: str,
) -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**_diagnostic_item(**{field_name: invalid_value}))


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("result", "unknown"),
        ("coverage", "unknown"),
    ],
)
def test_invalid_summary_enum_values_are_rejected(
    field_name: str,
    invalid_value: str,
) -> None:
    with pytest.raises(ValidationError):
        DiagnosticSummary(**_summary(**{field_name: invalid_value}))


def test_runtime_event_reference_works_without_path() -> None:
    reference = DiagnosticEvidenceReference(
        evidence_type="runtime_event",
        record_id="runtime-event-1",
    )

    assert reference.evidence_type is DiagnosticEvidenceType.RUNTIME_EVENT
    assert reference.record_id == "runtime-event-1"
    assert reference.path is None


def test_database_insight_reference_works_with_nested_path() -> None:
    reference = DiagnosticEvidenceReference(
        evidence_type="database_insight",
        record_id="runtime-event-2",
        path="raw_event.database.summary.insights[2]",
    )

    assert reference.model_dump(mode="json") == {
        "evidence_type": "database_insight",
        "record_id": "runtime-event-2",
        "path": "raw_event.database.summary.insights[2]",
    }


def test_database_insight_reference_without_path_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DiagnosticEvidenceReference(
            evidence_type="database_insight",
            record_id="runtime-event-2",
        )


def test_invalid_evidence_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DiagnosticEvidenceReference(
            evidence_type="source_snippet",
            record_id="source-1",
        )


def test_valid_finding() -> None:
    item = FlowDiagnosticItem(**_diagnostic_item())

    assert item.kind is DiagnosticItemKind.FINDING
    assert item.severity is DiagnosticSeverity.ERROR


def test_valid_observation() -> None:
    item = FlowDiagnosticItem(
        **_diagnostic_item(
            item_id="test-observation:v1:flow-123",
            kind="observation",
            rule_id="test_observation",
            severity="info",
            title="Deterministic observation",
            description="The persisted evidence satisfies the observation rule.",
        )
    )

    assert item.kind is DiagnosticItemKind.OBSERVATION
    assert item.severity is DiagnosticSeverity.INFO


def test_valid_context_gap() -> None:
    item = FlowDiagnosticItem(
        **_diagnostic_item(
            item_id="test-context-gap:v1:flow-123",
            kind="context_gap",
            rule_id="test_context_gap",
            severity="warning",
            title="Deterministic context gap",
            description="The evidence does not contain the context required by the test rule.",
        )
    )

    assert item.kind is DiagnosticItemKind.CONTEXT_GAP
    assert item.severity is DiagnosticSeverity.WARNING


def test_empty_evidence_references_are_rejected() -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**_diagnostic_item(evidence_references=[]))


def test_item_id_is_externally_required() -> None:
    values = _diagnostic_item()
    del values["item_id"]

    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**values)


@pytest.mark.parametrize("rule_version", [0, -1])
def test_non_positive_rule_version_is_rejected(rule_version: int) -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**_diagnostic_item(rule_version=rule_version))


@pytest.mark.parametrize("severity", ["error", "critical"])
def test_observation_rejects_error_and_critical_severity(severity: str) -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**_diagnostic_item(kind="observation", severity=severity))


@pytest.mark.parametrize("severity", ["error", "critical"])
def test_context_gap_rejects_error_and_critical_severity(severity: str) -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**_diagnostic_item(kind="context_gap", severity=severity))


@pytest.mark.parametrize("severity", ["error", "critical"])
def test_finding_accepts_error_and_critical_severity(severity: str) -> None:
    item = FlowDiagnosticItem(**_diagnostic_item(severity=severity))

    assert item.severity.value == severity


@pytest.mark.parametrize(
    "extra_field",
    ["root_cause", "hypothesis", "confidence", "recommendation", "metadata"],
)
def test_diagnostic_item_rejects_non_contract_fields(extra_field: str) -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticItem(**_diagnostic_item(**{extra_field: "not allowed"}))


@pytest.mark.parametrize(
    "field_name",
    ["finding_count", "observation_count", "context_gap_count"],
)
def test_summary_counts_cannot_be_negative(field_name: str) -> None:
    with pytest.raises(ValidationError):
        DiagnosticSummary(**_summary(**{field_name: -1}))


def test_zero_findings_and_no_issues_detected_is_valid() -> None:
    summary = DiagnosticSummary(
        **_summary(
            result="no_issues_detected",
            highest_severity=None,
            finding_count=0,
        )
    )

    assert summary.result is DiagnosticResult.NO_ISSUES_DETECTED
    assert summary.highest_severity is None


def test_positive_findings_and_issues_detected_is_valid() -> None:
    summary = DiagnosticSummary(**_summary(finding_count=2))

    assert summary.result is DiagnosticResult.ISSUES_DETECTED
    assert summary.finding_count == 2


def test_zero_findings_and_issues_detected_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DiagnosticSummary(**_summary(finding_count=0, highest_severity=None))


def test_positive_findings_and_no_issues_detected_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DiagnosticSummary(**_summary(result="no_issues_detected"))


def test_zero_findings_and_non_null_highest_severity_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DiagnosticSummary(
            **_summary(
                result="no_issues_detected",
                finding_count=0,
            )
        )


def test_positive_findings_require_highest_severity() -> None:
    with pytest.raises(ValidationError):
        DiagnosticSummary(**_summary(highest_severity=None))


def test_issues_detected_and_partial_coverage_can_coexist() -> None:
    summary = DiagnosticSummary(**_summary(coverage="partial"))

    assert summary.result is DiagnosticResult.ISSUES_DETECTED
    assert summary.coverage is DiagnosticCoverage.PARTIAL


def test_valid_report_with_findings() -> None:
    report = FlowDiagnosticReport(**_report())

    assert report.summary.finding_count == 1
    assert len(report.items) == 1
    assert report.items[0].kind is DiagnosticItemKind.FINDING


def test_valid_empty_report() -> None:
    report = FlowDiagnosticReport(
        **_report(
            summary=_summary(
                result="no_issues_detected",
                coverage="complete",
                highest_severity=None,
                finding_count=0,
            ),
            items=[],
        )
    )

    assert report.summary.result is DiagnosticResult.NO_ISSUES_DETECTED
    assert report.summary.coverage is DiagnosticCoverage.COMPLETE
    assert report.items == []


def test_report_rejects_summary_finding_count_mismatch() -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticReport(**_report(summary=_summary(finding_count=2)))


def test_report_rejects_summary_observation_count_mismatch() -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticReport(**_report(summary=_summary(observation_count=1)))


def test_report_rejects_summary_context_gap_count_mismatch() -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticReport(**_report(summary=_summary(context_gap_count=1)))


def test_report_rejects_incorrect_highest_finding_severity() -> None:
    items = [
        _diagnostic_item(
            item_id="test-finding:v1:entity-info",
            severity="info",
        ),
        _diagnostic_item(
            item_id="test-finding:v1:entity-critical",
            severity="critical",
        ),
    ]

    with pytest.raises(ValidationError):
        FlowDiagnosticReport(
            **_report(
                summary=_summary(
                    finding_count=2,
                    highest_severity="error",
                ),
                items=items,
            )
        )

    report = FlowDiagnosticReport(
        **_report(
            summary=_summary(
                finding_count=2,
                highest_severity="critical",
            ),
            items=items,
        )
    )
    assert report.summary.highest_severity is DiagnosticSeverity.CRITICAL


def test_report_rejects_duplicate_item_ids() -> None:
    item = _diagnostic_item()

    with pytest.raises(ValidationError):
        FlowDiagnosticReport(
            **_report(
                summary=_summary(finding_count=2),
                items=[item, item],
            )
        )


@pytest.mark.parametrize(
    "field_name",
    ["reconstruction_version", "diagnostic_ruleset_version"],
)
@pytest.mark.parametrize("invalid_version", [0, -1])
def test_report_versions_must_be_positive(
    field_name: str,
    invalid_version: int,
) -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticReport(**_report(**{field_name: invalid_version}))


def test_report_identity_serializes_correctly() -> None:
    report = FlowDiagnosticReport(**_report())
    serialized = report.model_dump(mode="json")

    assert serialized["reconstructed_flow_case_id"] == str(CASE_ID)
    assert serialized["project_id"] == str(PROJECT_ID)
    assert serialized["flow_id"] == "flow-123"


def test_persisted_report_adds_database_identity_without_changing_artifact_contract() -> (
    None
):
    report = PersistedFlowDiagnosticReport(report_id=REPORT_ID, **_report())

    assert report.report_id == REPORT_ID
    assert set(PersistedFlowDiagnosticReport.model_fields) == {
        *FlowDiagnosticReport.model_fields,
        "report_id",
    }


def test_nested_evidence_references_serialize_correctly() -> None:
    report = FlowDiagnosticReport(
        **_report(
            items=[
                _diagnostic_item(
                    evidence_references=[
                        _evidence_reference(
                            evidence_type="database_insight",
                            record_id="runtime-event-2",
                            path="raw_event.database.summary.insights[2]",
                        )
                    ]
                )
            ]
        )
    )

    serialized_reference = report.model_dump(mode="json")["items"][0][
        "evidence_references"
    ][0]

    assert serialized_reference == {
        "evidence_type": "database_insight",
        "record_id": "runtime-event-2",
        "path": "raw_event.database.summary.insights[2]",
    }


def test_report_rejects_provider_fields() -> None:
    with pytest.raises(ValidationError):
        FlowDiagnosticReport(**_report(provider="any-provider"))


def test_contracts_expose_only_declared_provider_neutral_fields() -> None:
    assert set(FlowDiagnosticItem.model_fields) == {
        "item_id",
        "kind",
        "rule_id",
        "rule_version",
        "severity",
        "title",
        "description",
        "evidence_references",
    }
    assert set(FlowDiagnosticReport.model_fields) == {
        "reconstructed_flow_case_id",
        "project_id",
        "flow_id",
        "reconstruction_version",
        "diagnostic_ruleset_version",
        "evidence_hash",
        "availability",
        "summary",
        "items",
    }
