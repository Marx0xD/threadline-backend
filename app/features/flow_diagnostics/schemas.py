from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.features.flow_diagnostics.enums import (
    DiagnosticAvailability,
    DiagnosticContext,
    DiagnosticCoverage,
    DiagnosticEvidenceType,
    DiagnosticItemKind,
    DiagnosticResult,
    DiagnosticSeverity,
)

_SEVERITY_ORDER = {
    DiagnosticSeverity.INFO: 0,
    DiagnosticSeverity.WARNING: 1,
    DiagnosticSeverity.ERROR: 2,
    DiagnosticSeverity.CRITICAL: 3,
}


class DiagnosticEvidenceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_type: DiagnosticEvidenceType
    record_id: str = Field(min_length=1)
    path: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_database_insight_path(self) -> DiagnosticEvidenceReference:
        if (
            self.evidence_type is DiagnosticEvidenceType.DATABASE_INSIGHT
            and self.path is None
        ):
            raise ValueError("database_insight evidence requires a path")

        return self


class FlowDiagnosticItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1)
    kind: DiagnosticItemKind
    rule_id: str = Field(min_length=1)
    rule_version: int = Field(gt=0)
    severity: DiagnosticSeverity
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    evidence_references: list[DiagnosticEvidenceReference] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_severity_for_kind(self) -> FlowDiagnosticItem:
        if self.kind in {
            DiagnosticItemKind.OBSERVATION,
            DiagnosticItemKind.CONTEXT_GAP,
        } and self.severity in {
            DiagnosticSeverity.ERROR,
            DiagnosticSeverity.CRITICAL,
        }:
            raise ValueError(
                f"{self.kind.value} items cannot have {self.severity.value} severity"
            )

        return self


class DiagnosticSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: DiagnosticResult
    coverage: DiagnosticCoverage
    highest_severity: DiagnosticSeverity | None
    finding_count: int = Field(ge=0)
    observation_count: int = Field(ge=0)
    context_gap_count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_finding_summary(self) -> DiagnosticSummary:
        if self.finding_count == 0:
            if self.result is not DiagnosticResult.NO_ISSUES_DETECTED:
                raise ValueError("zero findings require result=no_issues_detected")

            if self.highest_severity is not None:
                raise ValueError("zero findings require highest_severity=None")

            return self

        if self.result is not DiagnosticResult.ISSUES_DETECTED:
            raise ValueError("positive findings require result=issues_detected")

        if self.highest_severity is None:
            raise ValueError("positive findings require a highest_severity")

        return self


class FlowDiagnosticReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reconstructed_flow_case_id: UUID
    project_id: UUID
    flow_id: str = Field(min_length=1)

    reconstruction_version: int = Field(gt=0)
    diagnostic_ruleset_version: int = Field(gt=0)
    evidence_hash: str = Field(min_length=1)
    availability: list[DiagnosticContextAvailability]
    summary: DiagnosticSummary
    items: list[FlowDiagnosticItem]

    @model_validator(mode="after")
    def validate_item_summary_integrity(self) -> FlowDiagnosticReport:
        item_ids = [item.item_id for item in self.items]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("diagnostic item_id values must be unique")

        finding_items = [
            item for item in self.items if item.kind is DiagnosticItemKind.FINDING
        ]
        observation_count = sum(
            item.kind is DiagnosticItemKind.OBSERVATION for item in self.items
        )
        context_gap_count = sum(
            item.kind is DiagnosticItemKind.CONTEXT_GAP for item in self.items
        )

        if self.summary.finding_count != len(finding_items):
            raise ValueError("summary finding_count does not match report items")

        if self.summary.observation_count != observation_count:
            raise ValueError("summary observation_count does not match report items")

        if self.summary.context_gap_count != context_gap_count:
            raise ValueError("summary context_gap_count does not match report items")

        highest_finding_severity = max(
            (item.severity for item in finding_items),
            key=_SEVERITY_ORDER.__getitem__,
            default=None,
        )
        if self.summary.highest_severity is not highest_finding_severity:
            raise ValueError("summary highest_severity does not match finding items")

        return self
class DiagnosticContextAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: DiagnosticContext
    availability: DiagnosticAvailability
    reason: str | None = Field(
        default=None,
        min_length=1,
    )


class PersistedFlowDiagnosticReport(FlowDiagnosticReport):
    report_id: UUID
