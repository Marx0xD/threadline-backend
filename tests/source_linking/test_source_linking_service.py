import uuid
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Literal, cast
from unittest.mock import AsyncMock, Mock

import pytest

from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
)
from app.features.source_intelligence.schemas import SnapshotResolution
from app.features.source_linking.models import SourceLink
from app.features.source_linking.runtime_source_linker import (
    RuntimeSourceLinkResult,
    RuntimeSourceLinker,
)
from app.features.source_linking.service import (
    InvalidSnapshotResolutionError,
    ReconstructedFlowCaseNotFoundError,
    SourceLinkingService,
)
from app.features.source_linking.source_resolver import (
    RuntimeSourceClues,
    SourceCandidate,
    SourceResolutionStatus,
)

CASE_ID = uuid.UUID("00000000-0000-0000-0000-000000000101")
PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000102")
OTHER_PROJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000103")
SOURCE_VERSION_KEY = uuid.UUID("00000000-0000-0000-0000-000000000104")
OTHER_SOURCE_VERSION_KEY = uuid.UUID("00000000-0000-0000-0000-000000000105")
SNAPSHOT_ID = uuid.UUID("00000000-0000-0000-0000-000000000106")
FILE_ID = uuid.UUID("00000000-0000-0000-0000-000000000107")
ROUTE_ID = uuid.UUID("00000000-0000-0000-0000-000000000108")
SYMBOL_ID = uuid.UUID("00000000-0000-0000-0000-000000000109")
FLOW_ID = "flow-123"

SnapshotStatus = Literal[
    "missing_key",
    "waiting_snapshot",
    "resolved",
    "conflict",
]


def make_case(
    *,
    source_version_key: uuid.UUID | None = SOURCE_VERSION_KEY,
    http_method: str | None = "GET",
    http_route: str | None = "/users/{user_id}",
) -> ReconstructedFlowCase:
    return cast(
        ReconstructedFlowCase,
        SimpleNamespace(
            id=CASE_ID,
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
            source_version_key=source_version_key,
            http_method=http_method,
            http_route=http_route,
        ),
    )


def make_snapshot(*, project_id: uuid.UUID = PROJECT_ID) -> SourceSnapshot:
    return SourceSnapshot(
        id=SNAPSHOT_ID,
        project_id=project_id,
        snapshot_hash="a" * 64,
        is_dirty=False,
    )


def make_source_object(
    model: type[SourceFile | SourceRoute | SourceSymbol], id: uuid.UUID
):
    return model(id=id)


def make_link_result(
    *,
    status: SourceResolutionStatus = "matched",
    runtime_clues: RuntimeSourceClues | None = None,
    matched_file: SourceFile | None = None,
    matched_route: SourceRoute | None = None,
    matched_symbol: SourceSymbol | None = None,
    start_line: int | None = None,
    end_line: int | None = None,
    candidates: list[SourceCandidate] | None = None,
    clues_used: list[str] | None = None,
) -> RuntimeSourceLinkResult:
    return RuntimeSourceLinkResult(
        reconstructed_case_id=CASE_ID,
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
        source_version_key=SOURCE_VERSION_KEY,
        source_snapshot_id=SNAPSHOT_ID,
        status=status,
        runtime_clues=runtime_clues
        or RuntimeSourceClues(
            http_method="GET",
            http_route="/users/{user_id}",
        ),
        matched_file=matched_file,
        matched_route=matched_route,
        matched_symbol=matched_symbol,
        start_line=start_line,
        end_line=end_line,
        candidates=candidates or [],
        clues_used=clues_used or [],
    )


@dataclass
class ServiceHarness:
    service: SourceLinkingService
    case_repository: SimpleNamespace
    snapshot_service: SimpleNamespace
    linker: Mock
    source_link_repository: SimpleNamespace
    persisted_source_link: SourceLink


def make_harness(
    *,
    reconstructed_case: ReconstructedFlowCase | None,
    resolution: SnapshotResolution | object | None = None,
    link_result: RuntimeSourceLinkResult | None = None,
) -> ServiceHarness:
    case_repository = SimpleNamespace(
        get_case_by_project_and_flow=AsyncMock(return_value=reconstructed_case)
    )
    snapshot_service = SimpleNamespace(
        resolve_snapshot_by_source_version=AsyncMock(return_value=resolution)
    )
    linker = Mock(spec=RuntimeSourceLinker)
    linker.link.return_value = link_result
    persisted_source_link = cast(
        SourceLink,
        SimpleNamespace(id=uuid.uuid4()),
    )
    source_link_repository = SimpleNamespace(
        upsert_for_reconstructed_flow_case=AsyncMock(return_value=persisted_source_link)
    )

    service = SourceLinkingService(
        reconstructed_flow_case_repository=case_repository,
        source_intelligence_service=snapshot_service,
        runtime_source_linker=linker,
        source_link_repository=source_link_repository,
    )
    return ServiceHarness(
        service=service,
        case_repository=case_repository,
        snapshot_service=snapshot_service,
        linker=linker,
        source_link_repository=source_link_repository,
        persisted_source_link=persisted_source_link,
    )


def expected_runtime_clues(
    *,
    http_method: str | None = "GET",
    http_route: str | None = "/users/{user_id}",
) -> dict[str, str | None]:
    return {
        "http_method": http_method,
        "http_route": http_route,
        "handler": None,
        "symbol_name": None,
        "qualified_symbol_name": None,
        "relative_file_path": None,
    }


def assert_no_link_or_upsert(harness: ServiceHarness) -> None:
    harness.linker.link.assert_not_called()
    harness.source_link_repository.upsert_for_reconstructed_flow_case.assert_not_awaited()


@pytest.mark.asyncio
async def test_link_raises_not_found_when_reconstructed_case_does_not_exist() -> None:
    harness = make_harness(reconstructed_case=None)

    with pytest.raises(ReconstructedFlowCaseNotFoundError):
        await harness.service.link_reconstructed_flow_case(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    harness.case_repository.get_case_by_project_and_flow.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )
    harness.snapshot_service.resolve_snapshot_by_source_version.assert_not_awaited()
    assert_no_link_or_upsert(harness)


@pytest.mark.asyncio
async def test_link_persists_missing_key_when_case_has_no_source_version_key() -> None:
    reconstructed_case = make_case(source_version_key=None)
    resolution = SnapshotResolution(
        status="missing_key",
        source_version_key=None,
        snapshot=None,
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    result = await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    assert result is harness.persisted_source_link
    harness.snapshot_service.resolve_snapshot_by_source_version.assert_awaited_once_with(
        project_id=PROJECT_ID,
        source_version_key=None,
    )
    harness.linker.link.assert_not_called()
    harness.source_link_repository.upsert_for_reconstructed_flow_case.assert_awaited_once_with(
        reconstructed_flow_case_id=CASE_ID,
        values={
            "project_id": PROJECT_ID,
            "source_version_key": None,
            "source_snapshot_id": None,
            "status": "missing_key",
            "matched_source_file_id": None,
            "matched_source_route_id": None,
            "matched_source_symbol_id": None,
            "start_line": None,
            "end_line": None,
            "runtime_clues": expected_runtime_clues(),
            "clues_used": [],
            "candidates": [],
        },
    )


@pytest.mark.asyncio
async def test_link_preserves_source_version_key_when_snapshot_is_waiting() -> None:
    reconstructed_case = make_case()
    resolution = SnapshotResolution(
        status="waiting_snapshot",
        source_version_key=SOURCE_VERSION_KEY,
        snapshot=None,
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    harness.linker.link.assert_not_called()
    assert (
        harness.source_link_repository.upsert_for_reconstructed_flow_case.await_count
        == 1
    )
    values = harness.source_link_repository.upsert_for_reconstructed_flow_case.await_args.kwargs[
        "values"
    ]
    assert values["status"] == "waiting_snapshot"
    assert values["source_version_key"] == SOURCE_VERSION_KEY
    assert values["source_snapshot_id"] is None
    assert values["matched_source_file_id"] is None
    assert values["matched_source_route_id"] is None
    assert values["matched_source_symbol_id"] is None
    assert values["start_line"] is None
    assert values["end_line"] is None


@pytest.mark.asyncio
async def test_link_clears_match_fields_when_snapshot_resolution_conflicts() -> None:
    reconstructed_case = make_case()
    resolution = SnapshotResolution(
        status="conflict",
        source_version_key=SOURCE_VERSION_KEY,
        snapshot=None,
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    harness.linker.link.assert_not_called()
    assert (
        harness.source_link_repository.upsert_for_reconstructed_flow_case.await_count
        == 1
    )
    values = harness.source_link_repository.upsert_for_reconstructed_flow_case.await_args.kwargs[
        "values"
    ]
    assert values["status"] == "conflict"
    assert values["source_snapshot_id"] is None
    assert values["matched_source_file_id"] is None
    assert values["matched_source_route_id"] is None
    assert values["matched_source_symbol_id"] is None
    assert values["start_line"] is None
    assert values["end_line"] is None


@pytest.mark.asyncio
async def test_link_persists_json_safe_linker_result_when_snapshot_is_resolved() -> (
    None
):
    reconstructed_case = make_case()
    snapshot = make_snapshot()
    source_file = make_source_object(SourceFile, FILE_ID)
    source_route = make_source_object(SourceRoute, ROUTE_ID)
    source_symbol = make_source_object(SourceSymbol, SYMBOL_ID)
    candidate = SourceCandidate(
        source_file=source_file,
        source_route=source_route,
        source_symbol=source_symbol,
    )
    link_result = make_link_result(
        matched_file=source_file,
        matched_route=source_route,
        matched_symbol=source_symbol,
        start_line=40,
        end_line=55,
        candidates=[candidate],
        clues_used=["qualified_symbol_name"],
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=SnapshotResolution(
            status="resolved",
            source_version_key=SOURCE_VERSION_KEY,
            snapshot=snapshot,
        ),
        link_result=link_result,
    )

    result = await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    assert result is harness.persisted_source_link
    harness.linker.link.assert_called_once_with(
        reconstructed_case=reconstructed_case,
        snapshot=snapshot,
    )
    harness.source_link_repository.upsert_for_reconstructed_flow_case.assert_awaited_once_with(
        reconstructed_flow_case_id=CASE_ID,
        values={
            "project_id": PROJECT_ID,
            "source_version_key": SOURCE_VERSION_KEY,
            "source_snapshot_id": SNAPSHOT_ID,
            "status": "matched",
            "matched_source_file_id": FILE_ID,
            "matched_source_route_id": ROUTE_ID,
            "matched_source_symbol_id": SYMBOL_ID,
            "start_line": 40,
            "end_line": 55,
            "runtime_clues": expected_runtime_clues(),
            "clues_used": ["qualified_symbol_name"],
            "candidates": [
                {
                    "source_file_id": str(FILE_ID),
                    "source_route_id": str(ROUTE_ID),
                    "source_symbol_id": str(SYMBOL_ID),
                }
            ],
        },
    )


@pytest.mark.asyncio
async def test_link_explicitly_clears_match_fields_when_linker_returns_no_match() -> (
    None
):
    reconstructed_case = make_case()
    snapshot = make_snapshot()
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=SnapshotResolution(
            status="resolved",
            source_version_key=SOURCE_VERSION_KEY,
            snapshot=snapshot,
        ),
        link_result=make_link_result(
            status="no_match",
            clues_used=["http_route", "http_method"],
        ),
    )

    await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    values = harness.source_link_repository.upsert_for_reconstructed_flow_case.await_args.kwargs[
        "values"
    ]
    assert values["status"] == "no_match"
    assert values["matched_source_file_id"] is None
    assert values["matched_source_route_id"] is None
    assert values["matched_source_symbol_id"] is None
    assert values["start_line"] is None
    assert values["end_line"] is None


@pytest.mark.asyncio
async def test_link_rejects_snapshot_resolution_with_different_source_version_key() -> (
    None
):
    reconstructed_case = make_case()
    resolution = SnapshotResolution(
        status="waiting_snapshot",
        source_version_key=OTHER_SOURCE_VERSION_KEY,
        snapshot=None,
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    with pytest.raises(InvalidSnapshotResolutionError):
        await harness.service.link_reconstructed_flow_case(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    assert_no_link_or_upsert(harness)


@pytest.mark.asyncio
async def test_link_rejects_resolved_state_without_snapshot() -> None:
    reconstructed_case = make_case()
    resolution = SnapshotResolution(
        status="resolved",
        source_version_key=SOURCE_VERSION_KEY,
        snapshot=None,
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    with pytest.raises(InvalidSnapshotResolutionError):
        await harness.service.link_reconstructed_flow_case(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    assert_no_link_or_upsert(harness)


@pytest.mark.asyncio
async def test_link_rejects_resolved_snapshot_from_another_project() -> None:
    reconstructed_case = make_case()
    resolution = SnapshotResolution(
        status="resolved",
        source_version_key=SOURCE_VERSION_KEY,
        snapshot=make_snapshot(project_id=OTHER_PROJECT_ID),
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    with pytest.raises(InvalidSnapshotResolutionError):
        await harness.service.link_reconstructed_flow_case(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    assert_no_link_or_upsert(harness)


@pytest.mark.parametrize("status", ["missing_key", "waiting_snapshot", "conflict"])
@pytest.mark.asyncio
async def test_link_rejects_unresolved_state_when_snapshot_is_present(
    status: SnapshotStatus,
) -> None:
    source_version_key = None if status == "missing_key" else SOURCE_VERSION_KEY
    reconstructed_case = make_case(source_version_key=source_version_key)
    resolution = SnapshotResolution(
        status=status,
        source_version_key=source_version_key,
        snapshot=make_snapshot(),
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    with pytest.raises(InvalidSnapshotResolutionError):
        await harness.service.link_reconstructed_flow_case(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    assert_no_link_or_upsert(harness)


@pytest.mark.asyncio
async def test_link_rejects_unsupported_snapshot_resolution_status() -> None:
    reconstructed_case = make_case()
    resolution = cast(
        SnapshotResolution,
        SimpleNamespace(
            status="unexpected",
            source_version_key=SOURCE_VERSION_KEY,
            snapshot=None,
        ),
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=resolution,
    )

    with pytest.raises(InvalidSnapshotResolutionError):
        await harness.service.link_reconstructed_flow_case(
            project_id=PROJECT_ID,
            flow_id=FLOW_ID,
        )

    assert_no_link_or_upsert(harness)


@pytest.mark.asyncio
async def test_link_converts_all_runtime_clues_to_json_safe_values() -> None:
    reconstructed_case = make_case()
    snapshot = make_snapshot()
    runtime_clues = RuntimeSourceClues(
        http_method="POST",
        http_route=None,
        handler="create_user_handler",
        symbol_name="create_user",
        qualified_symbol_name="app.users.create_user",
        relative_file_path=None,
    )
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=SnapshotResolution(
            status="resolved",
            source_version_key=SOURCE_VERSION_KEY,
            snapshot=snapshot,
        ),
        link_result=make_link_result(
            status="no_match",
            runtime_clues=runtime_clues,
        ),
    )

    await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    values = harness.source_link_repository.upsert_for_reconstructed_flow_case.await_args.kwargs[
        "values"
    ]
    assert values["runtime_clues"] == {
        "http_method": "POST",
        "http_route": None,
        "handler": "create_user_handler",
        "symbol_name": "create_user",
        "qualified_symbol_name": "app.users.create_user",
        "relative_file_path": None,
    }


@pytest.mark.asyncio
async def test_link_converts_candidates_with_optional_matches_to_json_safe_values() -> (
    None
):
    reconstructed_case = make_case()
    snapshot = make_snapshot()
    source_file = make_source_object(SourceFile, FILE_ID)
    source_route = make_source_object(SourceRoute, ROUTE_ID)
    source_symbol = make_source_object(SourceSymbol, SYMBOL_ID)
    candidates = [
        SourceCandidate(
            source_file=source_file,
            source_route=source_route,
            source_symbol=source_symbol,
        ),
        SourceCandidate(source_file=source_file),
    ]
    harness = make_harness(
        reconstructed_case=reconstructed_case,
        resolution=SnapshotResolution(
            status="resolved",
            source_version_key=SOURCE_VERSION_KEY,
            snapshot=snapshot,
        ),
        link_result=make_link_result(
            status="ambiguous",
            candidates=candidates,
            clues_used=["symbol_name"],
        ),
    )

    await harness.service.link_reconstructed_flow_case(
        project_id=PROJECT_ID,
        flow_id=FLOW_ID,
    )

    values = harness.source_link_repository.upsert_for_reconstructed_flow_case.await_args.kwargs[
        "values"
    ]
    assert values["candidates"] == [
        {
            "source_file_id": str(FILE_ID),
            "source_route_id": str(ROUTE_ID),
            "source_symbol_id": str(SYMBOL_ID),
        },
        {
            "source_file_id": str(FILE_ID),
            "source_route_id": None,
            "source_symbol_id": None,
        },
    ]
