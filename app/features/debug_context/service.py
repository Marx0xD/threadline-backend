from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from app.features.debug_context.builder import (
    DebugContextBuilder,
    DebugContextIdentityMismatchError,
)
from app.features.debug_context.contracts import DebugContext, RelevantSourceSymbol
from app.features.flow_diagnostics.repository import FlowDiagnosticReportRepository
from app.features.flow_diagnostics.schemas import FlowDiagnosticReport
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.schemas import RetrievalResult
from app.features.source_intelligence.models import SourceFile, SourceSymbol
from app.features.source_intelligence.repository import SourceIntelligenceRepository
from app.features.source_intelligence.service import SourceIntelligenceService
from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import SourceLinkRepository

RelevanceOrigin = Literal[
    "case_source_link",
    "semantic_retrieval",
    "explicit",
]


class DebugContextServiceError(RuntimeError):
    """Base error for Debug Context retrieval and assembly failures."""


class ReconstructedFlowCaseNotFoundError(DebugContextServiceError):
    """Raised when the requested reconstructed case does not exist."""


class DiagnosticReportNotFoundError(DebugContextServiceError):
    """Raised when the requested diagnostic report does not exist."""


class RelevantSourceSymbolNotFoundError(DebugContextServiceError):
    """Raised when a selected source-symbol result cannot be resolved."""


class DebugContextConsistencyError(DebugContextServiceError):
    """Raised when retrieved upstream artifacts identify different evidence."""


class DebugContextService:
    """Retrieve existing artifacts and assemble a transient Debug Context."""

    def __init__(
        self,
        *,
        reconstructed_flow_repository: ReconstructedFlowCaseRepository,
        diagnostic_repository: FlowDiagnosticReportRepository,
        source_intelligence_service: SourceIntelligenceService,
        source_intelligence_repository: SourceIntelligenceRepository,
        source_link_repository: SourceLinkRepository,
    ) -> None:
        self.reconstructed_flow_repository = reconstructed_flow_repository
        self.diagnostic_repository = diagnostic_repository
        self.source_intelligence_service = source_intelligence_service
        self.source_intelligence_repository = source_intelligence_repository
        self.source_link_repository = source_link_repository

    async def build_context(
        self,
        *,
        project_id: UUID,
        flow_id: str,
        diagnostic_report_id: UUID,
        retrieval_results: Sequence[RetrievalResult] = (),
    ) -> DebugContext:
        reconstructed_case = (
            await self.reconstructed_flow_repository.get_case_by_project_and_flow(
                project_id=project_id,
                flow_id=flow_id,
            )
        )
        if reconstructed_case is None:
            raise ReconstructedFlowCaseNotFoundError(
                "No reconstructed flow case found for "
                f"project_id={project_id} and flow_id={flow_id}"
            )

        persisted_report = await self.diagnostic_repository.get_by_id(
            project_id=project_id,
            report_id=diagnostic_report_id,
        )
        if persisted_report is None:
            raise DiagnosticReportNotFoundError(
                "No diagnostic report found for "
                f"project_id={project_id} and report_id={diagnostic_report_id}"
            )

        diagnostic_report = FlowDiagnosticReport.model_validate(
            persisted_report.report_payload
        )
        source_snapshot_id = await self._resolve_source_snapshot_id(
            reconstructed_case=reconstructed_case,
        )
        source_link = await self.source_link_repository.get_by_project_and_flow_id(
            project_id=project_id,
            flow_id=flow_id,
        )
        relevant_source_symbols = await self._load_relevant_source_symbols(
            reconstructed_case=reconstructed_case,
            source_snapshot_id=source_snapshot_id,
            source_link=source_link,
            retrieval_results=retrieval_results,
        )

        builder = DebugContextBuilder(
            reconstructed_case=reconstructed_case,
            diagnostic_report_id=diagnostic_report_id,
            diagnostic_report=diagnostic_report,
            source_snapshot_id=source_snapshot_id,
            relevant_source_symbols=relevant_source_symbols,
        )
        try:
            return builder.build()
        except DebugContextIdentityMismatchError as exc:
            raise DebugContextConsistencyError(str(exc)) from exc

    async def _resolve_source_snapshot_id(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
    ) -> UUID | None:
        resolution = (
            await self.source_intelligence_service.resolve_snapshot_by_source_version(
                project_id=reconstructed_case.project_id,
                source_version_key=reconstructed_case.source_version_key,
            )
        )

        if resolution.source_version_key != reconstructed_case.source_version_key:
            raise DebugContextConsistencyError(
                "Source snapshot resolution returned a different source-version key"
            )

        if resolution.status == "resolved":
            snapshot = resolution.snapshot
            if snapshot is None:
                raise DebugContextConsistencyError(
                    "Resolved source snapshot state did not include a snapshot"
                )
            if snapshot.project_id != reconstructed_case.project_id:
                raise DebugContextConsistencyError(
                    "Resolved source snapshot belongs to a different project"
                )
            return snapshot.id

        if resolution.status == "conflict":
            raise DebugContextConsistencyError(
                "Source-version resolution reported a project conflict"
            )

        if resolution.snapshot is not None:
            raise DebugContextConsistencyError(
                "Unresolved source snapshot state unexpectedly included a snapshot"
            )

        return None

    async def _load_relevant_source_symbols(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        source_snapshot_id: UUID | None,
        source_link: SourceLink | None,
        retrieval_results: Sequence[RetrievalResult],
    ) -> list[RelevantSourceSymbol]:
        symbols: list[RelevantSourceSymbol] = []
        loaded_symbol_ids: set[UUID] = set()

        if source_link is not None:
            self._validate_source_link(
                reconstructed_case=reconstructed_case,
                source_snapshot_id=source_snapshot_id,
                source_link=source_link,
            )
            linked_symbol = await self._load_linked_source_symbol(
                project_id=reconstructed_case.project_id,
                source_snapshot_id=source_snapshot_id,
                source_link=source_link,
            )
            if linked_symbol is not None:
                symbols.append(linked_symbol)
                loaded_symbol_ids.add(linked_symbol.symbol_id)

        for result in retrieval_results:
            if result.artifact_type is not ArtifactType.SOURCE_SYMBOL:
                continue
            if result.artifact_id in loaded_symbol_ids:
                continue
            if result.project_id != reconstructed_case.project_id:
                raise DebugContextConsistencyError(
                    "Source-symbol retrieval result belongs to a different project"
                )
            if (
                source_snapshot_id is None
                or result.source_snapshot_id != source_snapshot_id
            ):
                raise DebugContextConsistencyError(
                    "Source-symbol retrieval result does not belong to the "
                    "reconstructed case snapshot"
                )

            source_symbol = (
                await self.source_intelligence_repository.get_symbol_by_project_and_id(
                    project_id=reconstructed_case.project_id,
                    symbol_id=result.artifact_id,
                )
            )
            if source_symbol is None:
                raise RelevantSourceSymbolNotFoundError(
                    "Selected source symbol was not found for "
                    f"project_id={reconstructed_case.project_id} and "
                    f"symbol_id={result.artifact_id}"
                )

            symbols.append(
                self._project_source_symbol(
                    source_symbol=source_symbol,
                    source_file=source_symbol.source_file,
                    source_snapshot_id=source_snapshot_id,
                    relevance_origin="semantic_retrieval",
                )
            )
            loaded_symbol_ids.add(source_symbol.id)

        return symbols

    def _validate_source_link(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        source_snapshot_id: UUID | None,
        source_link: SourceLink,
    ) -> None:
        if source_link.project_id != reconstructed_case.project_id:
            raise DebugContextConsistencyError(
                "Source link belongs to a different project"
            )
        if source_link.reconstructed_flow_case_id != reconstructed_case.id:
            raise DebugContextConsistencyError(
                "Source link belongs to a different reconstructed flow case"
            )
        if source_link.source_version_key != reconstructed_case.source_version_key:
            raise DebugContextConsistencyError(
                "Source link identifies a different source-version key"
            )
        if source_link.source_snapshot_id != source_snapshot_id:
            raise DebugContextConsistencyError(
                "Source link identifies a different source snapshot"
            )

    async def _load_linked_source_symbol(
        self,
        *,
        project_id: UUID,
        source_snapshot_id: UUID | None,
        source_link: SourceLink,
    ) -> RelevantSourceSymbol | None:
        symbol_id = source_link.matched_source_symbol_id
        if symbol_id is None:
            return None
        if source_snapshot_id is None:
            raise DebugContextConsistencyError(
                "Source link has a matched symbol without a resolved snapshot"
            )

        source_symbol = source_link.matched_source_symbol
        source_file = source_link.matched_source_file

        if source_symbol is None or source_file is None:
            source_symbol = (
                await self.source_intelligence_repository.get_symbol_by_project_and_id(
                    project_id=project_id,
                    symbol_id=symbol_id,
                )
            )
            if source_symbol is None:
                raise RelevantSourceSymbolNotFoundError(
                    "Matched source symbol was not found for "
                    f"project_id={project_id} and symbol_id={symbol_id}"
                )
            source_file = source_symbol.source_file

        if source_symbol.id != symbol_id:
            raise DebugContextConsistencyError(
                "Source link loaded a different matched source symbol"
            )

        return self._project_source_symbol(
            source_symbol=source_symbol,
            source_file=source_file,
            source_snapshot_id=source_snapshot_id,
            relevance_origin="case_source_link",
        )

    @staticmethod
    def _project_source_symbol(
        *,
        source_symbol: SourceSymbol,
        source_file: SourceFile,
        source_snapshot_id: UUID,
        relevance_origin: RelevanceOrigin,
    ) -> RelevantSourceSymbol:
        if source_symbol.source_file_id != source_file.id:
            raise DebugContextConsistencyError(
                "Source symbol and source file identities do not match"
            )
        if source_file.source_snapshot_id != source_snapshot_id:
            raise DebugContextConsistencyError(
                "Source symbol does not belong to the resolved source snapshot"
            )

        return RelevantSourceSymbol(
            symbol_id=source_symbol.id,
            source_file_id=source_file.id,
            relative_path=source_file.relative_path,
            symbol_type=source_symbol.symbol_type,
            name=source_symbol.name,
            qualified_name=source_symbol.qualified_name,
            start_line=source_symbol.start_line,
            end_line=source_symbol.end_line,
            relevance_origin=relevance_origin,
        )
