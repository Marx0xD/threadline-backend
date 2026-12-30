import uuid
from types import SimpleNamespace
from typing import cast

from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
)
from app.features.source_linking.runtime_source_linker import RuntimeSourceLinker
from app.features.source_linking.source_resolver import (
    RuntimeSourceClues,
    SourceCandidate,
    SourceResolution,
    SourceResolver,
)

CASE_ID = uuid.UUID("00000000-0000-0000-0000-000000000101")
PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000102")
SOURCE_VERSION_KEY = uuid.UUID("00000000-0000-0000-0000-000000000103")
SNAPSHOT_ID = uuid.UUID("00000000-0000-0000-0000-000000000104")


def make_case(
    *,
    http_method: str | None = " get ",
    http_route: str | None = "users/{user_id}/",
) -> ReconstructedFlowCase:
    return cast(
        ReconstructedFlowCase,
        SimpleNamespace(
            id=CASE_ID,
            project_id=PROJECT_ID,
            flow_id="flow-123",
            source_version_key=SOURCE_VERSION_KEY,
            http_method=http_method,
            http_route=http_route,
        ),
    )


def make_route(
    *,
    method: str = "GET",
    path: str = "/users/{user_id}",
    handler: str = "get_user",
    start_line: int | None = 20,
    end_line: int | None = 35,
) -> SourceRoute:
    return cast(
        SourceRoute,
        SimpleNamespace(
            method=method,
            path=path,
            handler=handler,
            start_line=start_line,
            end_line=end_line,
        ),
    )


def make_symbol(
    *,
    name: str = "get_user",
    qualified_name: str = "app.api.users.get_user",
    start_line: int | None = 40,
    end_line: int | None = 55,
) -> SourceSymbol:
    return cast(
        SourceSymbol,
        SimpleNamespace(
            name=name,
            qualified_name=qualified_name,
            start_line=start_line,
            end_line=end_line,
        ),
    )


def make_file(
    *,
    relative_path: str = "app/api/users.py",
    routes: tuple[SourceRoute, ...] = (),
    symbols: tuple[SourceSymbol, ...] = (),
) -> SourceFile:
    return cast(
        SourceFile,
        SimpleNamespace(
            relative_path=relative_path,
            source_routes=list(routes),
            source_symbols=list(symbols),
        ),
    )


def make_snapshot(*source_files: SourceFile) -> SourceSnapshot:
    return cast(
        SourceSnapshot,
        SimpleNamespace(
            id=SNAPSHOT_ID,
            source_files=list(source_files),
        ),
    )


class RecordingResolver:
    def __init__(self, resolution: SourceResolution) -> None:
        self.resolution = resolution
        self.calls: list[tuple[SourceSnapshot, RuntimeSourceClues]] = []

    def resolve(
        self,
        *,
        snapshot: SourceSnapshot,
        clues: RuntimeSourceClues,
    ) -> SourceResolution:
        self.calls.append((snapshot, clues))
        return self.resolution


def test_link_returns_matched_route_with_case_and_snapshot_identity() -> None:
    reconstructed_case = make_case()
    route = make_route()
    source_file = make_file(routes=(route,))
    snapshot = make_snapshot(source_file)

    result = RuntimeSourceLinker().link(
        reconstructed_case=reconstructed_case,
        snapshot=snapshot,
    )

    assert result.status == "matched"
    assert result.reconstructed_case_id == CASE_ID
    assert result.project_id == PROJECT_ID
    assert result.flow_id == "flow-123"
    assert result.source_version_key == SOURCE_VERSION_KEY
    assert result.source_snapshot_id == SNAPSHOT_ID
    assert result.runtime_clues == RuntimeSourceClues(
        http_method=" get ",
        http_route="users/{user_id}/",
    )
    assert result.matched_file is source_file
    assert result.matched_route is route
    assert result.matched_symbol is None
    assert result.start_line == 20
    assert result.end_line == 35
    assert len(result.candidates) == 1
    assert result.candidates[0].source_file is source_file
    assert result.candidates[0].source_route is route
    assert result.clues_used == ["http_route", "http_method"]


def test_link_returns_insufficient_runtime_clues_when_request_clues_are_missing() -> (
    None
):
    reconstructed_case = make_case(http_method=None, http_route=None)
    snapshot = make_snapshot()

    result = RuntimeSourceLinker().link(
        reconstructed_case=reconstructed_case,
        snapshot=snapshot,
    )

    assert result.status == "insufficient_runtime_clues"
    assert result.reconstructed_case_id == CASE_ID
    assert result.project_id == PROJECT_ID
    assert result.flow_id == "flow-123"
    assert result.source_version_key == SOURCE_VERSION_KEY
    assert result.source_snapshot_id == SNAPSHOT_ID
    assert result.runtime_clues == RuntimeSourceClues()
    assert result.matched_file is None
    assert result.matched_route is None
    assert result.matched_symbol is None
    assert result.candidates == []
    assert result.clues_used == []
    assert result.start_line is None
    assert result.end_line is None


def test_link_returns_no_match_when_route_is_absent_from_snapshot() -> None:
    reconstructed_case = make_case(
        http_method="GET",
        http_route="/missing",
    )
    snapshot = make_snapshot(
        make_file(routes=(make_route(),)),
    )

    result = RuntimeSourceLinker().link(
        reconstructed_case=reconstructed_case,
        snapshot=snapshot,
    )

    assert result.status == "no_match"
    assert result.matched_file is None
    assert result.matched_route is None
    assert result.matched_symbol is None
    assert result.candidates == []
    assert result.clues_used == ["http_route", "http_method"]
    assert result.start_line is None
    assert result.end_line is None


def test_link_preserves_ambiguous_route_candidates() -> None:
    reconstructed_case = make_case()
    first_route = make_route()
    second_route = make_route()
    first_file = make_file(
        relative_path="app/api/users.py",
        routes=(first_route,),
    )
    second_file = make_file(
        relative_path="app/admin/users.py",
        routes=(second_route,),
    )
    snapshot = make_snapshot(first_file, second_file)

    result = RuntimeSourceLinker().link(
        reconstructed_case=reconstructed_case,
        snapshot=snapshot,
    )

    assert result.status == "ambiguous"
    assert result.reconstructed_case_id == CASE_ID
    assert result.project_id == PROJECT_ID
    assert result.flow_id == "flow-123"
    assert result.source_version_key == SOURCE_VERSION_KEY
    assert result.source_snapshot_id == SNAPSHOT_ID
    assert len(result.candidates) == 2
    assert result.candidates[0].source_file is first_file
    assert result.candidates[1].source_file is second_file
    assert result.matched_file is None
    assert result.matched_route is None
    assert result.matched_symbol is None
    assert result.start_line is None
    assert result.end_line is None
    assert result.clues_used == ["http_route", "http_method"]


def test_link_returns_nullable_route_line_range_when_boundaries_are_missing() -> None:
    reconstructed_case = make_case()
    route = make_route(start_line=None, end_line=None)
    source_file = make_file(routes=(route,))

    result = RuntimeSourceLinker().link(
        reconstructed_case=reconstructed_case,
        snapshot=make_snapshot(source_file),
    )

    assert result.status == "matched"
    assert len(result.candidates) == 1
    assert result.matched_file is source_file
    assert result.matched_route is route
    assert result.matched_symbol is None
    assert result.start_line is None
    assert result.end_line is None
    assert result.clues_used == ["http_route", "http_method"]


def test_link_uses_symbol_line_range_before_route_line_range() -> None:
    reconstructed_case = make_case()
    route = make_route(start_line=20, end_line=35)
    symbol = make_symbol(start_line=60, end_line=75)
    source_file = make_file(routes=(route,), symbols=(symbol,))
    candidate = SourceCandidate(
        source_file=source_file,
        source_route=route,
        source_symbol=symbol,
    )
    resolver = RecordingResolver(
        SourceResolution(
            status="matched",
            matched_file=source_file,
            matched_route=route,
            matched_symbol=symbol,
            candidates=[candidate],
            clues_used=["qualified_symbol_name"],
        )
    )

    result = RuntimeSourceLinker(
        resolver=cast(SourceResolver, resolver),
    ).link(
        reconstructed_case=reconstructed_case,
        snapshot=make_snapshot(source_file),
    )

    assert result.status == "matched"
    assert len(result.candidates) == 1
    assert result.matched_file is source_file
    assert result.matched_route is route
    assert result.matched_symbol is symbol
    assert result.start_line == 60
    assert result.end_line == 75
    assert result.candidates[0] is candidate
    assert result.clues_used == ["qualified_symbol_name"]


def test_link_returns_symbol_only_match_with_symbol_line_range() -> None:
    reconstructed_case = make_case()
    symbol = make_symbol(start_line=80, end_line=95)
    source_file = make_file(symbols=(symbol,))
    candidate = SourceCandidate(
        source_file=source_file,
        source_route=None,
        source_symbol=symbol,
    )
    resolver = RecordingResolver(
        SourceResolution(
            status="matched",
            matched_file=source_file,
            matched_route=None,
            matched_symbol=symbol,
            candidates=[candidate],
            clues_used=["symbol_name"],
        )
    )

    result = RuntimeSourceLinker(
        resolver=cast(SourceResolver, resolver),
    ).link(
        reconstructed_case=reconstructed_case,
        snapshot=make_snapshot(source_file),
    )

    assert result.status == "matched"
    assert len(result.candidates) == 1
    assert result.matched_file is source_file
    assert result.matched_route is None
    assert result.matched_symbol is symbol
    assert result.start_line == 80
    assert result.end_line == 95
    assert result.candidates[0] is candidate
    assert result.clues_used == ["symbol_name"]


def test_link_passes_constructed_clues_and_exact_snapshot_to_resolver() -> None:
    reconstructed_case = make_case(
        http_method=" PATCH ",
        http_route="users/{user_id}/",
    )
    snapshot = make_snapshot()
    resolver = RecordingResolver(
        SourceResolution(
            status="no_match",
            candidates=[],
            clues_used=["http_route", "http_method"],
        )
    )

    result = RuntimeSourceLinker(
        resolver=cast(SourceResolver, resolver),
    ).link(
        reconstructed_case=reconstructed_case,
        snapshot=snapshot,
    )

    assert result.status == "no_match"
    assert len(resolver.calls) == 1
    supplied_snapshot, supplied_clues = resolver.calls[0]
    assert supplied_snapshot is snapshot
    assert supplied_clues == RuntimeSourceClues(
        http_method=" PATCH ",
        http_route="users/{user_id}/",
    )
    assert supplied_clues.http_method == reconstructed_case.http_method
    assert supplied_clues.http_route == reconstructed_case.http_route
