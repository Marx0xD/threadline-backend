import uuid
from dataclasses import asdict
from typing import Any

from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.source_intelligence.schemas import SnapshotResolution
from app.features.source_intelligence.service import SourceIntelligenceService
from app.features.source_linking.models import SourceLink
from app.features.source_linking.repository import SourceLinkRepository
from app.features.source_linking.runtime_source_linker import (
    RuntimeSourceLinker,
    RuntimeSourceLinkResult,
)
from app.features.source_linking.source_resolver import (
    RuntimeSourceClues,
    SourceCandidate,
)


class SourceLinkingServiceError(RuntimeError):
    """Base error for source-link orchestration failures."""


class ReconstructedFlowCaseNotFoundError(SourceLinkingServiceError):
    """Raised when the requested reconstructed flow case does not exist."""


class InvalidSnapshotResolutionError(SourceLinkingServiceError):
    """Raised when snapshot resolution returns an inconsistent state."""


class SourceLinkingService:
    def __init__(
        self,
        *,
        reconstructed_flow_case_repository: ReconstructedFlowCaseRepository,
        source_intelligence_service: SourceIntelligenceService,
        runtime_source_linker: RuntimeSourceLinker,
        source_link_repository: SourceLinkRepository,
    ) -> None:
        self.reconstructed_flow_case_repository = reconstructed_flow_case_repository
        self.source_intelligence_service = source_intelligence_service
        self.runtime_source_linker = runtime_source_linker
        self.source_link_repository = source_link_repository

    async def link_reconstructed_flow_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> SourceLink:
        reconstructed_case = (
            await self.reconstructed_flow_case_repository.get_case_by_project_and_flow(
                project_id=project_id,
                flow_id=flow_id,
            )
        )

        if reconstructed_case is None:
            raise ReconstructedFlowCaseNotFoundError(
                "Reconstructed flow case was not found for "
                f"project_id={project_id} and flow_id={flow_id}"
            )

        snapshot_resolution = (
            await self.source_intelligence_service.resolve_snapshot_by_source_version(
                project_id=reconstructed_case.project_id,
                source_version_key=reconstructed_case.source_version_key,
            )
        )

        self._validate_snapshot_resolution(
            reconstructed_case=reconstructed_case,
            resolution=snapshot_resolution,
        )

        if snapshot_resolution.status in {
            "missing_key",
            "waiting_snapshot",
            "conflict",
        }:
            values = self._build_unresolved_values(
                reconstructed_case=reconstructed_case,
                resolution=snapshot_resolution,
            )
        else:
            snapshot = snapshot_resolution.snapshot

            # Guaranteed by _validate_snapshot_resolution().
            assert snapshot is not None

            link_result = self.runtime_source_linker.link(
                reconstructed_case=reconstructed_case,
                snapshot=snapshot,
            )

            values = self._build_linked_values(
                reconstructed_case=reconstructed_case,
                link_result=link_result,
            )

        return await self.source_link_repository.upsert_for_reconstructed_flow_case(
            reconstructed_flow_case_id=reconstructed_case.id,
            values=values,
        )

    def _validate_snapshot_resolution(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        resolution: SnapshotResolution,
    ) -> None:
        if resolution.source_version_key != reconstructed_case.source_version_key:
            raise InvalidSnapshotResolutionError(
                "Snapshot resolution returned a different source-version key"
            )

        if resolution.status == "resolved":
            snapshot = resolution.snapshot

            if snapshot is None:
                raise InvalidSnapshotResolutionError(
                    "Resolved snapshot state did not include a source snapshot"
                )

            if snapshot.project_id != reconstructed_case.project_id:
                raise InvalidSnapshotResolutionError(
                    "Resolved source snapshot belongs to a different project"
                )

            return

        if resolution.status not in {
            "missing_key",
            "waiting_snapshot",
            "conflict",
        }:
            raise InvalidSnapshotResolutionError(
                f"Unsupported snapshot resolution status: {resolution.status}"
            )

        if resolution.snapshot is not None:
            raise InvalidSnapshotResolutionError(
                "Unresolved snapshot state unexpectedly included a source snapshot"
            )

    def _build_unresolved_values(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        resolution: SnapshotResolution,
    ) -> dict[str, Any]:
        runtime_clues = RuntimeSourceClues(
            http_method=reconstructed_case.http_method,
            http_route=reconstructed_case.http_route,
        )

        return {
            "project_id": reconstructed_case.project_id,
            "source_version_key": reconstructed_case.source_version_key,
            "source_snapshot_id": None,
            "status": resolution.status,
            "matched_source_file_id": None,
            "matched_source_route_id": None,
            "matched_source_symbol_id": None,
            "start_line": None,
            "end_line": None,
            "runtime_clues": self._runtime_clues_to_dict(runtime_clues),
            "clues_used": [],
            "candidates": [],
        }

    def _build_linked_values(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        link_result: RuntimeSourceLinkResult,
    ) -> dict[str, Any]:
        return {
            "project_id": reconstructed_case.project_id,
            "source_version_key": link_result.source_version_key,
            "source_snapshot_id": link_result.source_snapshot_id,
            "status": link_result.status,
            "matched_source_file_id": (
                link_result.matched_file.id
                if link_result.matched_file is not None
                else None
            ),
            "matched_source_route_id": (
                link_result.matched_route.id
                if link_result.matched_route is not None
                else None
            ),
            "matched_source_symbol_id": (
                link_result.matched_symbol.id
                if link_result.matched_symbol is not None
                else None
            ),
            "start_line": link_result.start_line,
            "end_line": link_result.end_line,
            "runtime_clues": self._runtime_clues_to_dict(link_result.runtime_clues),
            "clues_used": list(link_result.clues_used),
            "candidates": [
                self._candidate_to_dict(candidate)
                for candidate in link_result.candidates
            ],
        }

    @staticmethod
    def _runtime_clues_to_dict(
        runtime_clues: RuntimeSourceClues,
    ) -> dict[str, str | None]:
        return {
            name: str(value) if isinstance(value, uuid.UUID) else value
            for name, value in asdict(runtime_clues).items()
        }

    @staticmethod
    def _candidate_to_dict(
        candidate: SourceCandidate,
    ) -> dict[str, str | None]:
        return {
            "source_file_id": str(candidate.source_file.id),
            "source_route_id": (
                str(candidate.source_route.id)
                if candidate.source_route is not None
                else None
            ),
            "source_symbol_id": (
                str(candidate.source_symbol.id)
                if candidate.source_symbol is not None
                else None
            ),
        }
