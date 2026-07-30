import uuid
from dataclasses import dataclass, field

from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
)
from app.features.source_linking.source_resolver import (
    RuntimeSourceClues,
    SourceCandidate,
    SourceResolution,
    SourceResolutionStatus,
    SourceResolver,
)


@dataclass(frozen=True)
class RuntimeSourceLinkResult:
    """
    Complete pure-computation result for one reconstructed flow case
    against one exact source snapshot.
    """

    reconstructed_case_id: uuid.UUID
    project_id: uuid.UUID
    flow_id: str

    source_version_key: uuid.UUID | None
    source_snapshot_id: uuid.UUID

    status: SourceResolutionStatus
    runtime_clues: RuntimeSourceClues

    matched_file: SourceFile | None = None
    matched_route: SourceRoute | None = None
    matched_symbol: SourceSymbol | None = None

    start_line: int | None = None
    end_line: int | None = None

    candidates: list[SourceCandidate] = field(default_factory=list)
    clues_used: list[str] = field(default_factory=list)


class RuntimeSourceLinker:
    """
    Link one reconstructed runtime case to one already-loaded,
    exact source snapshot.

    Must remain pure:
    - no database access
    - no repository access
    - no snapshot lookup
    - no filesystem access
    - no network access
    - no persistence
    """

    def __init__(
        self,
        resolver: SourceResolver | None = None,
    ) -> None:
        self.resolver = resolver or SourceResolver()

    def link(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        snapshot: SourceSnapshot,
    ) -> RuntimeSourceLinkResult:
        clues = RuntimeSourceClues(
            http_method=reconstructed_case.http_method,
            http_route=reconstructed_case.http_route,
        )

        resolution = self.resolver.resolve(
            snapshot=snapshot,
            clues=clues,
        )

        return self._build_result(
            reconstructed_case=reconstructed_case,
            snapshot=snapshot,
            clues=clues,
            resolution=resolution,
        )

    def _build_result(
        self,
        *,
        reconstructed_case: ReconstructedFlowCase,
        snapshot: SourceSnapshot,
        clues: RuntimeSourceClues,
        resolution: SourceResolution,
    ) -> RuntimeSourceLinkResult:
        """
        Convert a SourceResolution into the complete linker result.

        Preserve:
        - case identity
        - project identity
        - selected source-version key
        - exact snapshot identity
        - resolution status
        - matched file, route, or symbol
        - candidate collection
        - clues used
        - source line range
        """
        matched_source = resolution.matched_symbol or resolution.matched_route

        return RuntimeSourceLinkResult(
            reconstructed_case_id=reconstructed_case.id,
            project_id=reconstructed_case.project_id,
            flow_id=reconstructed_case.flow_id,
            source_version_key=reconstructed_case.source_version_key,
            source_snapshot_id=snapshot.id,
            status=resolution.status,
            runtime_clues=clues,
            matched_file=resolution.matched_file,
            matched_route=resolution.matched_route,
            matched_symbol=resolution.matched_symbol,
            start_line=matched_source.start_line if matched_source else None,
            end_line=matched_source.end_line if matched_source else None,
            candidates=resolution.candidates,
            clues_used=resolution.clues_used,
        )
