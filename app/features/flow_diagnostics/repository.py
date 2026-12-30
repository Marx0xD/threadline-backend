from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.features.flow_diagnostics.enums import (
    DiagnosticCoverage,
    DiagnosticResult,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.model import FlowDiagnosticReportModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class FlowDiagnosticReportRepositoryError(Exception):
    """Base error for flow diagnostic report persistence failures."""


class FlowDiagnosticReportConstraintError(FlowDiagnosticReportRepositoryError):
    """Raised when flow diagnostic report persistence violates a database constraint."""



class FlowDiagnosticReportRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(
        self,
        *,
        project_id: UUID,
        report_id: UUID,
    ) -> FlowDiagnosticReportModel | None:
        """
        Load one persisted diagnostic report by its primary key.

        Parameters
        ----------
        report_id:
            Primary key of the diagnostic report.

        Returns
        -------
        FlowDiagnosticReportModel | None
            The persisted report if found, otherwise None.
        """
        try:
            query = (
                select(FlowDiagnosticReportModel)
                .where(
                    FlowDiagnosticReportModel.id == report_id,
                    FlowDiagnosticReportModel.project_id == project_id,
                )
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            raise FlowDiagnosticReportRepositoryError(
                "Error occurred while fetching diagnostic report."
            ) from e

    async def list_for_flow(
        self,
        *,
        project_id: UUID,
        flow_id: str,
        limit: int,
        offset: int,
    ) -> list[FlowDiagnosticReportModel]:
        """List a project's reports for one flow, newest first."""
        try:
            query = (
                select(FlowDiagnosticReportModel)
                .where(
                    FlowDiagnosticReportModel.project_id == project_id,
                    FlowDiagnosticReportModel.flow_id == flow_id,
                )
                .order_by(FlowDiagnosticReportModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            result = await self.db.execute(query)
            return list(result.scalars().all())
        except Exception as e:
            raise FlowDiagnosticReportRepositoryError(
                "Error occurred while listing diagnostic reports for flow."
            ) from e

    async def list_for_project(
        self,
        *,
        project_id: UUID,
        limit: int,
        offset: int,
    ) -> list[FlowDiagnosticReportModel]:
        """List diagnostic reports for a project, newest first."""
        try:
            query = (
                select(FlowDiagnosticReportModel)
                .where(FlowDiagnosticReportModel.project_id == project_id)
                .order_by(FlowDiagnosticReportModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            result = await self.db.execute(query)
            return list(result.scalars().all())
        except Exception as e:
            raise FlowDiagnosticReportRepositoryError(
                "Error occurred while listing diagnostic reports for project."
            ) from e

    async def get_by_run_identity(
        self,
        *,
        reconstructed_flow_case_id: UUID,
        reconstruction_version: int,
        diagnostic_ruleset_version: int,
        evidence_hash: str,
    ) -> FlowDiagnosticReportModel | None:
        """
        Load the exact diagnostic report produced for a deterministic
        diagnostic run.

        The run identity is defined by:

        - reconstructed_flow_case_id
        - reconstruction_version
        - diagnostic_ruleset_version
        - evidence_hash

        Parameters
        ----------
        reconstructed_flow_case_id:
            Reconstructed flow case being diagnosed.

        reconstruction_version:
            Version of the reconstruction algorithm/output.

        diagnostic_ruleset_version:
            Version of the diagnostic ruleset used for evaluation.

        evidence_hash:
            Hash identifying the exact reconstruction evidence.

        Returns
        -------
        FlowDiagnosticReportModel | None
            Matching persisted report if one exists, otherwise None.
        """
        try:
            query = (
                select(FlowDiagnosticReportModel)
                .where(
                    FlowDiagnosticReportModel.reconstructed_flow_case_id
                    == reconstructed_flow_case_id,
                    FlowDiagnosticReportModel.reconstruction_version
                    == reconstruction_version,
                    FlowDiagnosticReportModel.diagnostic_ruleset_version
                    == diagnostic_ruleset_version,
                    FlowDiagnosticReportModel.evidence_hash == evidence_hash,
                )
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            raise FlowDiagnosticReportRepositoryError(
                "Error occurred while fetching diagnostic report."
            ) from e

    async def get_latest_for_flow(
        self,
        *,
        project_id: UUID,
        flow_id: str,
    ) -> FlowDiagnosticReportModel | None:
        """
        Load the most recently persisted diagnostic report for a flow.

        Parameters
        ----------
        project_id:
            Threadline project owning the flow.

        flow_id:
            Runtime flow identifier.

        Returns
        -------
        FlowDiagnosticReportModel | None
            Most recent diagnostic report for the flow, otherwise None.
        """
        try:
            query =(
                select(FlowDiagnosticReportModel)
                .where(
                    FlowDiagnosticReportModel.project_id == project_id,
                    FlowDiagnosticReportModel.flow_id == flow_id,
                )
                .order_by(FlowDiagnosticReportModel.created_at.desc())
                .limit(1)
                
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            raise FlowDiagnosticReportRepositoryError(
            "Error occurred while fetching latest diagnostic report for flow."
        ) from e        
    async def create(
        self,
        *,
        reconstructed_flow_case_id: UUID,
        project_id: UUID,
        flow_id: str,
        reconstruction_version: int,
        diagnostic_ruleset_version: int,
        evidence_hash: str,
        result: DiagnosticResult,
        coverage: DiagnosticCoverage,
        highest_severity: DiagnosticSeverity | None,
        finding_count: int,
        observation_count: int,
        context_gap_count: int,
        report_payload: dict[str, Any],
    ) -> FlowDiagnosticReportModel:
        """
        Persist an already-computed diagnostic report.

        This method does not:

        - evaluate diagnostic rules
        - derive summary fields
        - derive availability
        - determine whether a run should be reused

        All diagnostic computation must already be complete before
        calling this repository method.

        Parameters
        ----------
        reconstructed_flow_case_id:
            Reconstructed case this report belongs to.

        project_id:
            Project owning the reconstructed flow.

        flow_id:
            Runtime flow identifier.

        reconstruction_version:
            Reconstruction version used by the analyzed case.

        diagnostic_ruleset_version:
            Ruleset version used to produce the report.

        evidence_hash:
            Evidence hash from the reconstructed case.

        result:
            Overall diagnostic result.

        coverage:
            Diagnostic coverage achieved for the run.

        highest_severity:
            Highest severity among finding items.
            None when there are no findings.

        finding_count:
            Number of finding items in the report.

        observation_count:
            Number of observation items in the report.

        context_gap_count:
            Number of context-gap items in the report.

        report_payload:
            JSON-serializable representation of the full
            FlowDiagnosticReport.

        Returns
        -------
        FlowDiagnosticReportModel
            Newly persisted diagnostic report.
        """
        try:
            report = FlowDiagnosticReportModel(
                reconstructed_flow_case_id=reconstructed_flow_case_id,
                project_id=project_id,
                flow_id=flow_id,
                reconstruction_version=reconstruction_version,
                diagnostic_ruleset_version=diagnostic_ruleset_version,
                evidence_hash=evidence_hash,
                result=result,
                coverage=coverage,
                highest_severity=highest_severity,
                finding_count=finding_count,
                observation_count=observation_count,
                context_gap_count=context_gap_count,
                report_payload=report_payload,
            )
            self.db.add(report)
            await self.db.flush()
            
            return report
        except IntegrityError as e:
            raise FlowDiagnosticReportConstraintError(
            "Diagnostic report violates a database constraint."
        ) from e

        except Exception as e:
            raise FlowDiagnosticReportRepositoryError(
            "Error occurred while creating diagnostic report."
        ) from e
