from __future__ import annotations

from typing import Any
from uuid import UUID

from app.features.flow_diagnostics.identity import (
    DiagnosticRunIdentity,
    build_diagnostic_run_identity,
)
from app.features.flow_diagnostics.schemas import (
    DiagnosticContextAvailability,
    DiagnosticSummary,
    FlowDiagnosticItem,
    FlowDiagnosticReport,
)
from app.features.flow_diagnostics.enums import (
    DiagnosticAvailability,
    DiagnosticContext,
    DiagnosticCoverage,
    DiagnosticItemKind,
    DiagnosticResult,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.rules.evaluator import DiagnosticEvaluationContext, DiagnosticRuleEvaluationResult, DiagnosticRuleEvaluator
from app.features.flow_diagnostics.enums import DiagnosticContext, DiagnosticAvailability
class FlowDiagnosticAnalyzer:
    """
    Pure deterministic flow diagnostic analyzer.

    Responsibilities:
    - consume reconstructed flow data
    - consume referenced runtime events
    - run deterministic diagnostic evaluators
    - derive diagnostic availability / coverage
    - build the diagnostic summary
    - return FlowDiagnosticReport

    """
    
    def __init__(self, *, rule_evaluator: DiagnosticRuleEvaluator) -> None:
        self._rule_evaluator = rule_evaluator

    def analyze(
        self,
        *,
        reconstructed_flow_case_id: UUID,
        project_id: UUID,
        flow_id: str,
        reconstruction_version: int,
        evidence_hash: str,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]] | None,
        terminal_state: str,
    ) -> FlowDiagnosticReport:
        """
        Build a complete deterministic diagnostic report.
        """
        evaluation_results = self._evaluate_rules(
            case_file=case_file,
            runtime_events=runtime_events,
            reconstructed_flow_case_id=reconstructed_flow_case_id,
            reconstruction_version=reconstruction_version,
            terminal_state=terminal_state,
        )
        items = list(evaluation_results.items)
        availability = self._derive_availability(
            case_file=case_file,
            runtime_events=runtime_events,
        )
        coverage = self._derive_coverage(
            availability=availability)
        summary = self._build_summary(
            items=items,
            coverage=coverage,
            
        )
        return FlowDiagnosticReport(
            reconstructed_flow_case_id=reconstructed_flow_case_id,
            project_id=project_id,
            flow_id=flow_id,
            reconstruction_version=reconstruction_version,
            diagnostic_ruleset_version=evaluation_results.diagnostic_ruleset_version,
            evidence_hash=evidence_hash,
            availability=availability,
            summary=summary,
            items=items,
        )

    def _evaluate_rules(
        self,
        *,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]] | None,
        reconstructed_flow_case_id: UUID,
        reconstruction_version: int,
        terminal_state: str,
    ) -> DiagnosticRuleEvaluationResult:
        request = case_file.get("request")

        context = DiagnosticEvaluationContext(
            reconstructed_flow_case_id=reconstructed_flow_case_id,
            reconstruction_version=reconstruction_version,
            terminal_state=terminal_state,
            request=request,
            timeline=case_file.get("timeline"),
            operations=case_file.get("operations"),
            errors=case_file.get("errors"),
            database=case_file.get("db"),
            http_status_code=(
                request.get("http_status_code")
                if request is not None
                else None
            ),
            runtime_events=runtime_events,
        )

        return self._rule_evaluator.evaluate(
            context=context,
        )

    def _derive_availability(
        self,
        *,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]] | None,
    ) -> list[DiagnosticContextAvailability]:
        """
        Determine which diagnostic evidence contexts were available,
        partial, absent, or unavailable.
        """
        availability: list[DiagnosticContextAvailability] = []
        _MISSING = object()

        request = case_file.get("request", _MISSING)
        timeline = case_file.get("timeline", _MISSING)
        operations = case_file.get("operations", _MISSING)
        errors = case_file.get("errors", _MISSING)
        database = case_file.get("db", _MISSING)
        evidence = case_file.get("evidence", _MISSING)

        reconstruction_values = (
            request,
            timeline,
            operations,
            errors,
            evidence,
        )

        reconstruction_available = all(
            value is not _MISSING
            for value in reconstruction_values
        )

        reconstruction_partial = (
            not reconstruction_available
            and any(
                value is not _MISSING
                for value in reconstruction_values
            )
        )

        database_available = (
            isinstance(database, dict)
            and database.get("telemetry_present") is True
        )

        runtime_evidence_available = runtime_events is not None

        if reconstruction_available:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.RECONSTRUCTION,
                    availability=DiagnosticAvailability.AVAILABLE,
                    reason=None,
                )
            )
        elif reconstruction_partial:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.RECONSTRUCTION,
                    availability=DiagnosticAvailability.PARTIAL,
                    reason="Some reconstructed diagnostic context was unavailable.",
                )
            )
        else:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.RECONSTRUCTION,
                    availability=DiagnosticAvailability.UNAVAILABLE,
                    reason="Reconstructed diagnostic context was unavailable.",
                )
            )

        if database_available:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.DATABASE,
                    availability=DiagnosticAvailability.AVAILABLE,
                    reason=None,
                )
            )
        else:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.DATABASE,
                    availability=DiagnosticAvailability.UNAVAILABLE,
                    reason="Database telemetry was unavailable.",
                )
            )

        if runtime_evidence_available:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.RUNTIME_EVIDENCE,
                    availability=DiagnosticAvailability.AVAILABLE,
                    reason=None,
                )
            )
        else:
            availability.append(
                DiagnosticContextAvailability(
                    context=DiagnosticContext.RUNTIME_EVIDENCE,
                    availability=DiagnosticAvailability.UNAVAILABLE,
                    reason="Runtime evidence was unavailable.",
                )
            )

        return availability
    def _build_summary(
        self,
        *,
        items: list[FlowDiagnosticItem],
        coverage: DiagnosticCoverage,
        
    ) -> DiagnosticSummary:
        """
        Derive deterministic report summary from emitted items.
        """
        _SEVERITY_ORDER = {
            DiagnosticSeverity.INFO: 0,
            DiagnosticSeverity.WARNING: 1,
            DiagnosticSeverity.ERROR: 2,
            DiagnosticSeverity.CRITICAL: 3,

     }
        finding_items = [
        item
        for item in items
        if item.kind is DiagnosticItemKind.FINDING
        ]
        highest_severity = max(
            (item.severity for item in finding_items),
            key=_SEVERITY_ORDER.__getitem__,
            default=None,
        )
        observation_count = len([item for item in items if item.kind is DiagnosticItemKind.OBSERVATION])
        context_gap_count = len([item for item in items if item.kind is DiagnosticItemKind.CONTEXT_GAP])
        finding_count = len([item for item in items if item.kind is DiagnosticItemKind.FINDING])
        context_gap_count = len([item for item in items if item.kind is DiagnosticItemKind.CONTEXT_GAP])
        result = (
            DiagnosticResult.ISSUES_DETECTED
            if finding_count > 0
            else DiagnosticResult.NO_ISSUES_DETECTED
        )
        return DiagnosticSummary(
            result=result,
            context_gap_count=context_gap_count,
            observation_count=observation_count,
            finding_count=finding_count,
            highest_severity=highest_severity,
            coverage=coverage,
        )  
        
    def _derive_coverage(
        self,
        *,
        availability: list[DiagnosticContextAvailability],
    ) -> DiagnosticCoverage:
        """
        Derive overall diagnostic coverage from evidence availability.

        Rules:
        - reconstruction unavailable -> UNAVAILABLE
        - any other context unavailable -> LIMITED
        - any context partial -> PARTIAL
        - otherwise -> COMPLETE
        """
        reconstruction = next(
            (
                context
                for context in availability
                if context.context is DiagnosticContext.RECONSTRUCTION
            ),
            None,
        )

        if (
            reconstruction is None
            or reconstruction.availability is DiagnosticAvailability.UNAVAILABLE
        ):
            return DiagnosticCoverage.UNAVAILABLE

        if any(
            context.availability is DiagnosticAvailability.UNAVAILABLE
            for context in availability
        ):
            return DiagnosticCoverage.LIMITED

        if any(
            context.availability is DiagnosticAvailability.PARTIAL
            for context in availability
        ):
            return DiagnosticCoverage.PARTIAL

        return DiagnosticCoverage.COMPLETE
    def _build_run_identity(
        self,
        *,
        reconstructed_flow_case_id: UUID,
        reconstruction_version: int,
        evidence_hash: str,
    ) -> DiagnosticRunIdentity:
        """
        Build the identity of this diagnostic computation.
        """
        return build_diagnostic_run_identity(
            reconstructed_flow_case_id=reconstructed_flow_case_id,
            reconstruction_version=reconstruction_version,
            evidence_hash=evidence_hash,
        )