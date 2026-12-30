from dataclasses import dataclass, field
from typing import Literal

from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
)

SourceResolutionStatus = Literal[
    "matched",
    "ambiguous",
    "no_match",
    "insufficient_runtime_clues",
]


@dataclass(frozen=True)
class RuntimeSourceClues:
    http_method: str | None = None
    http_route: str | None = None
    handler: str | None = None
    symbol_name: str | None = None
    qualified_symbol_name: str | None = None
    relative_file_path: str | None = None


@dataclass(frozen=True)
class SourceCandidate:
    source_file: SourceFile
    source_route: SourceRoute | None = None
    source_symbol: SourceSymbol | None = None


@dataclass(frozen=True)
class SourceResolution:
    status: SourceResolutionStatus
    matched_file: SourceFile | None = None
    matched_route: SourceRoute | None = None
    matched_symbol: SourceSymbol | None = None
    candidates: list[SourceCandidate] = field(default_factory=list)
    clues_used: list[str] = field(default_factory=list)


class SourceResolver:
    def resolve(
        self,
        *,
        snapshot: SourceSnapshot,
        clues: RuntimeSourceClues,
    ) -> SourceResolution:
        """
        Resolve runtime clues against an already-loaded source snapshot.

        Rules:
        - No usable clues -> insufficient_runtime_clues
        - Usable clues with no candidates -> no_match
        - Exactly one candidate -> matched
        - Multiple candidates -> ambiguous

        Must remain pure:
        - no database access
        - no repository access
        - no filesystem access
        - no network access
        """

        route_clues = self._get_usable_clues(
            clues,
            resolution_path="route",
        )
        symbol_clues = self._get_usable_clues(
            clues,
            resolution_path="symbol",
        )

        if not route_clues and not symbol_clues:
            return self._build_insufficient_clues_resolution()

        if route_clues:
            route_candidates = self._find_route_candidates(
                snapshot=snapshot,
                clues=clues,
            )

            if route_candidates:
                if self._normalize_name(clues.handler) is not None:
                    route_clues.append("handler")
                if self._normalize_file_path(clues.relative_file_path) is not None:
                    route_clues.append("relative_file_path")

                narrowed_route_candidates = self._narrow_route_candidates(
                    candidates=route_candidates,
                    clues=clues,
                )

                return self._build_resolution_from_candidates(
                    candidates=narrowed_route_candidates,
                    clues_used=route_clues,
                )

        if symbol_clues:
            symbol_candidates = self._find_symbol_candidates(
                snapshot=snapshot,
                clues=clues,
            )

            if symbol_candidates:
                if self._normalize_file_path(clues.relative_file_path) is not None:
                    symbol_clues.append("relative_file_path")

                symbol_candidates = self._narrow_symbol_candidates(
                    candidates=symbol_candidates,
                    clues=clues,
                )

            return self._build_resolution_from_candidates(
                candidates=symbol_candidates,
                clues_used=symbol_clues,
            )

        return self._build_no_match_resolution(
            clues_used=route_clues,
        )

    def _get_usable_clues(
        self,
        clues: RuntimeSourceClues,
        *,
        resolution_path: Literal["route", "symbol"],
    ) -> list[str]:
        if resolution_path == "route":
            if self._normalize_route(clues.http_route) is None:
                return []

            route_clues = ["http_route"]
            if self._normalize_http_method(clues.http_method) is not None:
                route_clues.append("http_method")
            return route_clues

        if self._normalize_name(clues.qualified_symbol_name) is not None:
            return ["qualified_symbol_name"]

        if self._normalize_name(clues.symbol_name) is not None:
            return ["symbol_name"]

        return []

    def _find_route_candidates(
        self,
        *,
        snapshot: SourceSnapshot,
        clues: RuntimeSourceClues,
    ) -> list[SourceCandidate]:
        normalized_runtime_route = self._normalize_route(clues.http_route)

        if normalized_runtime_route is None:
            return []

        normalized_runtime_method = self._normalize_http_method(
            clues.http_method,
        )

        candidates: list[SourceCandidate] = []

        for source_file in snapshot.source_files:
            for source_route in source_file.source_routes:
                normalized_source_route = self._normalize_route(
                    source_route.path,
                )

                if normalized_source_route != normalized_runtime_route:
                    continue

                if normalized_runtime_method is not None:
                    normalized_source_method = self._normalize_http_method(
                        source_route.method,
                    )

                    if normalized_source_method != normalized_runtime_method:
                        continue

                candidates.append(
                    SourceCandidate(
                        source_file=source_file,
                        source_route=source_route,
                    )
                )

        return candidates

    def _narrow_route_candidates(
        self,
        *,
        candidates: list[SourceCandidate],
        clues: RuntimeSourceClues,
    ) -> list[SourceCandidate]:
        """
        Narrow route candidates using optional clues.

        Possible narrowing clues:
        - handler
        - relative file path
        """
        if not candidates:
            return []

        valid_candidates = candidates

        normalized_handler = self._normalize_name(clues.handler)

        if normalized_handler is not None:
            valid_candidates = [
                candidate
                for candidate in valid_candidates
                if candidate.source_route is not None
                and self._normalize_name(candidate.source_route.handler)
                == normalized_handler
            ]

        normalized_file_path = self._normalize_file_path(clues.relative_file_path)

        if normalized_file_path is not None:
            valid_candidates = [
                candidate
                for candidate in valid_candidates
                if self._normalize_file_path(candidate.source_file.relative_path)
                == normalized_file_path
            ]

        return valid_candidates

    def _find_symbol_candidates(
        self,
        *,
        snapshot: SourceSnapshot,
        clues: RuntimeSourceClues,
    ) -> list[SourceCandidate]:
        """
        Find symbol candidates when route matching cannot be performed
        or produces no candidates.
        """
        candidate_symbol_candidates: list[SourceCandidate] = []
        if not snapshot:
            return []

        normalized_qualified_name = self._normalize_name(clues.qualified_symbol_name)

        if normalized_qualified_name is not None:
            normalized_symbol_name = normalized_qualified_name
            use_qualified_name = True
        else:
            normalized_symbol_name = self._normalize_name(clues.symbol_name)
            use_qualified_name = False

        if normalized_symbol_name is None:
            return []

        if not snapshot.source_files:
            return []

        source_files = snapshot.source_files
        for source_file in source_files:
            file_symbol = source_file.source_symbols
            if not file_symbol:
                continue

            for source_symbol in file_symbol:
                if use_qualified_name:
                    normalized_source_name = self._normalize_name(
                        source_symbol.qualified_name
                    )
                else:
                    normalized_source_name = self._normalize_name(source_symbol.name)
                if normalized_symbol_name != normalized_source_name:
                    continue

                candidate_symbol_candidates.append(
                    SourceCandidate(
                        source_file=source_file,
                        source_route=None,
                        source_symbol=source_symbol,
                    )
                )

        return candidate_symbol_candidates

    def _narrow_symbol_candidates(
        self,
        *,
        candidates: list[SourceCandidate],
        clues: RuntimeSourceClues,
    ) -> list[SourceCandidate]:
        """
        Narrow symbol candidates using a file-path clue.
        """
        if not candidates:
            return []
        normalized_path_clue = self._normalize_file_path(clues.relative_file_path)

        if normalized_path_clue is None:
            return candidates
        valid_source_candidates = [
            candidate
            for candidate in candidates
            if (
                self._normalize_file_path(candidate.source_file.relative_path)
                == normalized_path_clue
            )
        ]

        return valid_source_candidates

    def _build_resolution_from_candidates(
        self,
        *,
        candidates: list[SourceCandidate],
        clues_used: list[str],
    ) -> SourceResolution:
        """
        Convert candidate count into matched, ambiguous, or no_match.
        """
        if not candidates:
            return SourceResolution(
                status="no_match",
                matched_file=None,
                matched_route=None,
                matched_symbol=None,
                candidates=[],
                clues_used=clues_used,
            )
        if len(candidates) == 1:
            candidate = candidates[0]

            return SourceResolution(
                status="matched",
                matched_file=candidate.source_file,
                matched_route=candidate.source_route,
                matched_symbol=candidate.source_symbol,
                candidates=candidates,
                clues_used=clues_used,
            )

        return SourceResolution(
            status="ambiguous",
            candidates=candidates,
            clues_used=clues_used,
        )

    def _build_insufficient_clues_resolution(
        self,
    ) -> SourceResolution:
        return SourceResolution(
            status="insufficient_runtime_clues",
            candidates=[],
            clues_used=[],
        )

    def _build_no_match_resolution(
        self,
        *,
        clues_used: list[str],
    ) -> SourceResolution:
        return SourceResolution(
            status="no_match",
            candidates=[],
            clues_used=clues_used,
        )

    def _normalize_http_method(
        self,
        method: str | None,
    ) -> str | None:
        if method is None:
            return None

        normalized_method = method.strip()

        if not normalized_method:
            return None

        return normalized_method.upper()

    def _normalize_route(
        self,
        route: str | None,
    ) -> str | None:
        if route is None:
            return None

        normalized_route = route.strip()

        if not normalized_route:
            return None

        normalized_route = normalized_route.replace("\\", "/")

        if not normalized_route.startswith("/"):
            normalized_route = f"/{normalized_route}"

        if normalized_route != "/":
            normalized_route = normalized_route.rstrip("/")

        return normalized_route

    def _normalize_name(
        self,
        name: str | None,
    ) -> str | None:
        if name is None:
            return None

        normalized_name = name.strip()

        if not normalized_name:
            return None

        return normalized_name

    def _normalize_file_path(
        self,
        path: str | None,
    ) -> str | None:
        if path is None:
            return None

        normalized_path = path.strip()

        if not normalized_path:
            return None

        normalized_path = normalized_path.replace("\\", "/")

        while normalized_path.startswith("./"):
            normalized_path = normalized_path[2:]

        return normalized_path
