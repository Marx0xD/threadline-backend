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

    Must not:
    - query repositories
    - access the database
    - perform HTTP/network calls
    - persist results
    """

    def analyze(
        self,
        *,
        reconstructed_flow_case_id: UUID,
        project_id: UUID,
        flow_id: str,
        reconstruction_version: int,
        evidence_hash: str,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]],
    ) -> FlowDiagnosticReport:
        """
        Build a complete deterministic diagnostic report.
        """
        ...

    def _evaluate_rules(
        self,
        *,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]],
        reconstructed_flow_case_id: UUID,
        reconstruction_version: int,
    ) -> list[FlowDiagnosticItem]:
        """
        Run all supported diagnostic evaluators and return their items.
        """
        ...

    def _evaluate_http_rules(
        self,
        *,
        case_file: dict[str, Any],
    ) -> list[FlowDiagnosticItem]:
        """
        Evaluate HTTP diagnostic rules.
        """
        ...

    def _evaluate_error_rules(
        self,
        *,
        case_file: dict[str, Any],
    ) -> list[FlowDiagnosticItem]:
        """
        Evaluate captured-error rules.
        """
        ...

    def _evaluate_flow_rules(
        self,
        *,
        case_file: dict[str, Any],
        reconstructed_flow_case_id: UUID,
    ) -> list[FlowDiagnosticItem]:
        """
        Evaluate flow-level rules.
        """
        ...

    def _evaluate_operation_rules(
        self,
        *,
        case_file: dict[str, Any],
        reconstruction_version: int,
    ) -> list[FlowDiagnosticItem]:
        """
        Evaluate operation rules.

        Must handle:
        - operation.failed
        - operation.missing_completion
        - operation.orphaned
        - operation.parent_child_status_mismatch
        """
        ...

    def _evaluate_database_rules(
        self,
        *,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]],
    ) -> list[FlowDiagnosticItem]:
        """
        Evaluate database rules.
        """
        ...

    def _derive_availability(
        self,
        *,
        case_file: dict[str, Any],
        runtime_events: list[dict[str, Any]],
    ) -> list[DiagnosticContextAvailability]:
        """
        Determine which diagnostic evidence contexts were available,
        partial, absent, or unavailable.
        """
        ...

    def _build_summary(
        self,
        *,
        items: list[FlowDiagnosticItem],
    ) -> DiagnosticSummary:
        """
        Derive deterministic report summary from emitted items.
        """
        ...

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