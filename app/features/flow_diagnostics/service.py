from __future__ import annotations

from typing import Any
from uuid import UUID
from app.features.ingestion.models import RawRuntimeEvent
from app.features.flow_diagnostics.analyzer import FlowDiagnosticAnalyzer
from app.features.flow_diagnostics.identity import DIAGNOSTIC_RULESET_VERSION
from app.features.flow_diagnostics.model import FlowDiagnosticReportModel
from app.features.flow_diagnostics.repository import (
    FlowDiagnosticReportConstraintError,
    FlowDiagnosticReportRepository,
    FlowDiagnosticReportRepositoryError,
)
from app.features.flow_diagnostics.schemas import (
    FlowDiagnosticReport,
    PersistedFlowDiagnosticReport,
)
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository
from sqlalchemy.ext.asyncio import AsyncSession


class FlowDiagnosticServiceError(Exception):
    """Base error for flow diagnostic service failures."""


class ReconstructedFlowCaseNotFoundError(FlowDiagnosticServiceError):
    """Raised when no reconstructed flow case exists for a requested flow."""


class FlowDiagnosticPersistenceError(FlowDiagnosticServiceError):
    """Raised when a diagnostic report cannot be persisted."""


class FlowDiagnosticService:
    def __init__(
        self,
        *,
        db: AsyncSession,
        diagnostic_repository: FlowDiagnosticReportRepository,
        reconstructed_flow_repository: ReconstructedFlowCaseRepository,
        runtime_evidence_repository: RuntimeEvidenceRepository,
        analyzer: FlowDiagnosticAnalyzer,
    ) -> None:
        self.db = db
        self.diagnostic_repository = diagnostic_repository
        self.reconstructed_flow_repository = reconstructed_flow_repository
        self.runtime_evidence_repository = runtime_evidence_repository
        self.analyzer = analyzer

    async def diagnose_flow(
        self,
        *,
        project_id: UUID,
        flow_id: str,
    ) -> PersistedFlowDiagnosticReport:
        """
        Return diagnostics for the current reconstructed flow.

        If an exact report already exists for the current:
        - reconstructed case
        - reconstruction version
        - evidence hash
        - diagnostic ruleset version

        reuse that report.

        Otherwise:
        - load runtime evidence
        - analyze the reconstructed flow
        - persist the report
        - return it
        """
        reconstructed_flow_case = (
            await self.reconstructed_flow_repository.get_case_by_project_and_flow(
                project_id=project_id,
                flow_id=flow_id,
            )
        )

        if reconstructed_flow_case is None:
            raise ReconstructedFlowCaseNotFoundError(
                "No reconstructed flow case found for "
                f"project_id={project_id} and flow_id={flow_id}"
            )

        existing_report = await self.diagnostic_repository.get_by_run_identity(
            reconstructed_flow_case_id=reconstructed_flow_case.id,
            reconstruction_version=reconstructed_flow_case.reconstruction_version,
            diagnostic_ruleset_version=DIAGNOSTIC_RULESET_VERSION,
            evidence_hash=reconstructed_flow_case.evidence_hash,
        )

        if existing_report is not None:
            return self._deserialize_report(
                persisted_report=existing_report,
            )

        runtime_events = await self._get_runtime_events(
            project_id=project_id,
            flow_id=flow_id,
        )

        report = self._analyze(
            reconstructed_flow_case=reconstructed_flow_case,
            runtime_events=runtime_events,
        )

        try:
            persisted_report = await self._persist_report(report=report)
            await self.db.commit()

        except FlowDiagnosticReportConstraintError:
            await self.db.rollback()

            existing_report = await self.diagnostic_repository.get_by_run_identity(
                reconstructed_flow_case_id=reconstructed_flow_case.id,
                reconstruction_version=reconstructed_flow_case.reconstruction_version,
                diagnostic_ruleset_version=DIAGNOSTIC_RULESET_VERSION,
                evidence_hash=reconstructed_flow_case.evidence_hash,
            )

            if existing_report is None:
                raise FlowDiagnosticPersistenceError(
                    "Diagnostic report conflicted during persistence "
                    "but no existing report could be loaded."
                )

            return self._deserialize_report(
                persisted_report=existing_report,
            )

        except FlowDiagnosticReportRepositoryError as exc:
            await self.db.rollback()

            raise FlowDiagnosticPersistenceError(
                "Failed to persist diagnostic report."
            ) from exc

        except Exception:
            await self.db.rollback()
            raise

        return self._deserialize_report(persisted_report=persisted_report)

    async def get_latest_report(
        self,
        *,
        project_id: UUID,
        flow_id: str,
    ) -> PersistedFlowDiagnosticReport | None:
        """
        Return the most recently persisted diagnostic report.

        This method does not run diagnostics or recompute anything.
        """
        try:
            persisted_report = await self.diagnostic_repository.get_latest_for_flow(
                project_id=project_id,
                flow_id=flow_id,
            )
        except FlowDiagnosticReportRepositoryError as exc:
            raise FlowDiagnosticServiceError(
                "Failed to fetch latest diagnostic report."
            ) from exc

        if persisted_report is None:
            return None

        return self._deserialize_report(
            persisted_report=persisted_report,
        )

    async def get_report_by_id(
        self,
        *,
        project_id: UUID,
        report_id: UUID,
    ) -> PersistedFlowDiagnosticReport | None:
        """Return one project-scoped persisted diagnostic report."""
        try:
            persisted_report = await self.diagnostic_repository.get_by_id(
                project_id=project_id,
                report_id=report_id,
            )
        except FlowDiagnosticReportRepositoryError as exc:
            raise FlowDiagnosticServiceError(
                "Failed to fetch diagnostic report."
            ) from exc

        if persisted_report is None:
            return None
        return self._deserialize_report(persisted_report=persisted_report)

    async def list_reports_for_flow(
        self,
        *,
        project_id: UUID,
        flow_id: str,
        limit: int,
        offset: int,
    ) -> list[PersistedFlowDiagnosticReport]:
        """Return project-scoped diagnostic history for one flow."""
        try:
            persisted_reports = await self.diagnostic_repository.list_for_flow(
                project_id=project_id,
                flow_id=flow_id,
                limit=limit,
                offset=offset,
            )
        except FlowDiagnosticReportRepositoryError as exc:
            raise FlowDiagnosticServiceError(
                "Failed to list diagnostic reports for flow."
            ) from exc
        return [
            self._deserialize_report(persisted_report=report)
            for report in persisted_reports
        ]

    async def list_reports_for_project(
        self,
        *,
        project_id: UUID,
        limit: int,
        offset: int,
    ) -> list[PersistedFlowDiagnosticReport]:
        """Return persisted diagnostic reports for a project."""
        try:
            persisted_reports = await self.diagnostic_repository.list_for_project(
                project_id=project_id,
                limit=limit,
                offset=offset,
            )
        except FlowDiagnosticReportRepositoryError as exc:
            raise FlowDiagnosticServiceError(
                "Failed to list diagnostic reports for project."
            ) from exc
        return [
            self._deserialize_report(persisted_report=report)
            for report in persisted_reports
        ]

    async def _get_runtime_events(
        self,
        *,
        project_id: UUID,
        flow_id: str,
    ) -> list[dict[str, Any]] | None:
        """
        Load runtime evidence for the flow.

        Empty list:
            Runtime evidence was successfully loaded but contains no events.

        None:
            Runtime evidence could not be made available.

        Replace the repository method below with the actual runtime
        evidence repository method used by Threadline.
        """
        
        try:
            runtime_events = await self.runtime_evidence_repository.events_by_project_and_flow_id(
                project_id=project_id,
                flow_id=flow_id,
            )
            if len(runtime_events) == 0:
                return []
            return [self._runtime_event_to_dict(event) for event in runtime_events]
        except RuntimeError:
                return None
        
    def _analyze(
        self,
        *,
        reconstructed_flow_case,
        runtime_events: list[dict[str, Any]] | None,
    ) -> FlowDiagnosticReport:
        """
        Run pure deterministic diagnostic analysis.
        """
        return self.analyzer.analyze(
            reconstructed_flow_case_id=reconstructed_flow_case.id,
            project_id=reconstructed_flow_case.project_id,
            flow_id=reconstructed_flow_case.flow_id,
            reconstruction_version=reconstructed_flow_case.reconstruction_version,
            evidence_hash=reconstructed_flow_case.evidence_hash,
            case_file=reconstructed_flow_case.case_file,
            runtime_events=runtime_events,
            terminal_state=reconstructed_flow_case.terminal_state,
        )

    async def _persist_report(
        self,
        *,
        report: FlowDiagnosticReport,
    ) -> FlowDiagnosticReportModel:
        """
        Persist an already-computed diagnostic report.
        """
        return await self.diagnostic_repository.create(
            reconstructed_flow_case_id=report.reconstructed_flow_case_id,
            project_id=report.project_id,
            flow_id=report.flow_id,
            reconstruction_version=report.reconstruction_version,
            diagnostic_ruleset_version=report.diagnostic_ruleset_version,
            evidence_hash=report.evidence_hash,
            result=report.summary.result,
            coverage=report.summary.coverage,
            highest_severity=report.summary.highest_severity,
            finding_count=report.summary.finding_count,
            observation_count=report.summary.observation_count,
            context_gap_count=report.summary.context_gap_count,
            report_payload=report.model_dump(mode="json"),
        )

    def _deserialize_report(
        self,
        *,
        persisted_report: FlowDiagnosticReportModel,
    ) -> PersistedFlowDiagnosticReport:
        """
        Convert the persisted JSONB payload back into the report schema.
        """
        return PersistedFlowDiagnosticReport.model_validate(
            {
                **persisted_report.report_payload,
                "report_id": persisted_report.id,
            }
        )
        
    from typing import Any


    def _runtime_event_to_dict(
        self,
        event: RawRuntimeEvent,
    ) -> dict[str, Any]:
        return {
        "id": event.id,
        "sdk_name": event.sdk_name,
        "sdk_version": event.sdk_version,
        "received_at": event.received_at,
        "event_id": event.event_id,
        "event_kind": event.event_kind,
        "status": event.status,
        "event_family": event.event_family,
        "event_phase": event.event_phase,
        "service_name": event.service_name,
        "environment": event.environment,
        "flow_id": event.flow_id,
        "parent_flow_id": event.parent_flow_id,
        "correlation_id": event.correlation_id,
        "operation_id": event.operation_id,
        "parent_operation_id": event.parent_operation_id,
        "trace_id": event.trace_id,
        "span_id": event.span_id,
        "parent_span_id": event.parent_span_id,
        "event_timestamp": event.event_timestamp,
        "duration_ms": event.duration_ms,
        "transport": event.transport,
        "route": event.route,
        "http_method": event.http_method,
        "http_url": event.http_url,
        "http_status_code": event.http_status_code,
        "db_system": event.db_system,
        "db_driver": event.db_driver,
        "db_query_count": event.db_query_count,
        "db_failed_query_count": event.db_failed_query_count,
        "db_total_duration_ms": event.db_total_duration_ms,
        "db_slow_query_count": event.db_slow_query_count,
        "db_unique_fingerprint_count": event.db_unique_fingerprint_count,
        "db_repeated_fingerprint_count": event.db_repeated_fingerprint_count,
        "has_error": event.has_error,
        "is_terminal": event.is_terminal,
        "is_custom_user_step": event.is_custom_user_step,
        "error_type": event.error_type,
        "error_message": event.error_message,
        "raw_event": event.raw_event,
        "classified_event": event.classified_event,
        "indexed_fields": event.indexed_fields,
        "metadata_json": event.metadata_json,
        "project_id": event.project_id,
        "ingestion_key_id": event.ingestion_key_id,
        "source_version_key": event.source_version_key,
    }
