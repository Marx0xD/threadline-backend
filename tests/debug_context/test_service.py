from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app.features.debug_context.service import (
    DebugContextConsistencyError,
    DebugContextService,
    DiagnosticReportNotFoundError,
    ReconstructedFlowCaseNotFoundError,
)
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.schemas import RetrievalResult
from app.features.source_intelligence.models import (
    SourceFile,
    SourceSnapshot,
    SourceSymbol,
)
from app.features.source_intelligence.schemas import SnapshotResolution
from app.features.source_linking.models import SourceLink

CASE_ID = UUID("00000000-0000-0000-0000-000000000401")
PROJECT_ID = UUID("00000000-0000-0000-0000-000000000402")
REPORT_ID = UUID("00000000-0000-0000-0000-000000000403")
SOURCE_VERSION_KEY = UUID("00000000-0000-0000-0000-000000000404")
SNAPSHOT_ID = UUID("00000000-0000-0000-0000-000000000405")
LINKED_FILE_ID = UUID("00000000-0000-0000-0000-000000000406")
LINKED_SYMBOL_ID = UUID("00000000-0000-0000-0000-000000000407")
RETRIEVED_FILE_ID = UUID("00000000-0000-0000-0000-000000000408")
RETRIEVED_SYMBOL_ID = UUID("00000000-0000-0000-0000-000000000409")


def _case() -> ReconstructedFlowCase:
    case_file = {
        "case": {
            "project_id": str(PROJECT_ID),
            "flow_id": "flow-1",
            "reconstruction_version": 1,
        },
        "source_version": {
            "source_version_key": str(SOURCE_VERSION_KEY),
            "source_event_id": "event-1",
            "selection_rule": "terminal_keyed_event",
        },
        "request": {
            "start_event_id": "event-1",
            "completion_event_id": "event-1",
        },
        "timeline": [
            {
                "event_id": "event-1",
                "event_kind": "http.request.completed",
                "event_family": "http",
                "event_phase": "completed",
                "status": "completed",
                "timestamp": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
                "operation_id": "operation-1",
                "parent_operation_id": None,
                "has_error": False,
                "is_terminal": True,
                "duration_ms": 10.0,
            }
        ],
        "operations": [
            {
                "operation_id": "operation-1",
                "parent_operation_id": None,
                "event_ids": ["event-1"],
                "event_kinds": ["http.request.completed"],
                "event_count": 1,
                "started_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
                "completed_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
                "status": "completed",
                "error_count": 0,
                "children": [],
            }
        ],
        "db": {"query_count": 0, "duration_ms": 0},
        "errors": [],
        "evidence": {"event_count": 1, "event_ids": ["event-1"]},
    }
    return cast(
        ReconstructedFlowCase,
        SimpleNamespace(
            id=CASE_ID,
            project_id=PROJECT_ID,
            flow_id="flow-1",
            service_name="orders-api",
            source_version_key=SOURCE_VERSION_KEY,
            environment="test",
            terminal_state="completed",
            started_at=datetime(2026, 1, 1, tzinfo=UTC),
            completed_at=datetime(2026, 1, 1, tzinfo=UTC),
            duration_ms=10,
            http_method="GET",
            http_route="/orders",
            http_status_code=200,
            has_error=False,
            error_count=0,
            db_query_count=0,
            db_duration_ms=0,
            reconstruction_version=1,
            evidence_hash="a" * 64,
            case_file=case_file,
        ),
    )


def _report_payload() -> dict:
    return {
        "reconstructed_flow_case_id": str(CASE_ID),
        "project_id": str(PROJECT_ID),
        "flow_id": "flow-1",
        "reconstruction_version": 1,
        "diagnostic_ruleset_version": 1,
        "evidence_hash": "a" * 64,
        "availability": [],
        "summary": {
            "result": "no_issues_detected",
            "coverage": "complete",
            "highest_severity": None,
            "finding_count": 0,
            "observation_count": 0,
            "context_gap_count": 0,
        },
        "items": [],
    }


def _source_file(file_id: UUID, path: str) -> SourceFile:
    return SourceFile(
        id=file_id,
        source_snapshot_id=SNAPSHOT_ID,
        relative_path=path,
        file_hash="b" * 64,
        language="python",
        parse_status="parsed",
        error=None,
    )


def _source_symbol(
    symbol_id: UUID,
    source_file: SourceFile,
    name: str,
) -> SourceSymbol:
    symbol = SourceSymbol(
        id=symbol_id,
        source_file_id=source_file.id,
        symbol_type="function",
        name=name,
        qualified_name=f"orders.{name}",
        start_line=10,
        end_line=20,
    )
    symbol.source_file = source_file
    return symbol


@pytest.mark.asyncio
async def test_service_retrieves_inputs_and_builds_without_persistence_or_ai() -> None:
    reconstructed_case = _case()
    snapshot = SourceSnapshot(
        id=SNAPSHOT_ID,
        project_id=PROJECT_ID,
        snapshot_hash="c" * 64,
        head_commit="d" * 40,
        is_dirty=False,
    )
    linked_file = _source_file(LINKED_FILE_ID, "orders/routes.py")
    linked_symbol = _source_symbol(
        LINKED_SYMBOL_ID,
        linked_file,
        "get_orders",
    )
    retrieved_file = _source_file(RETRIEVED_FILE_ID, "orders/service.py")
    retrieved_symbol = _source_symbol(
        RETRIEVED_SYMBOL_ID,
        retrieved_file,
        "load_orders",
    )
    source_link = cast(
        SourceLink,
        SimpleNamespace(
            project_id=PROJECT_ID,
            reconstructed_flow_case_id=CASE_ID,
            source_version_key=SOURCE_VERSION_KEY,
            source_snapshot_id=SNAPSHOT_ID,
            matched_source_symbol_id=LINKED_SYMBOL_ID,
            matched_source_symbol=linked_symbol,
            matched_source_file=linked_file,
        ),
    )

    reconstructed_repository = SimpleNamespace(
        get_case_by_project_and_flow=AsyncMock(return_value=reconstructed_case)
    )
    diagnostic_repository = SimpleNamespace(
        get_by_id=AsyncMock(
            return_value=SimpleNamespace(
                id=REPORT_ID,
                report_payload=_report_payload(),
            )
        )
    )
    source_intelligence_service = SimpleNamespace(
        resolve_snapshot_by_source_version=AsyncMock(
            return_value=SnapshotResolution(
                status="resolved",
                source_version_key=SOURCE_VERSION_KEY,
                snapshot=snapshot,
            )
        )
    )
    source_intelligence_repository = SimpleNamespace(
        get_symbol_by_project_and_id=AsyncMock(return_value=retrieved_symbol)
    )
    source_link_repository = SimpleNamespace(
        get_by_project_and_flow_id=AsyncMock(return_value=source_link)
    )
    service = DebugContextService(
        reconstructed_flow_repository=reconstructed_repository,
        diagnostic_repository=diagnostic_repository,
        source_intelligence_service=source_intelligence_service,
        source_intelligence_repository=source_intelligence_repository,
        source_link_repository=source_link_repository,
    )
    retrieval_result = RetrievalResult(
        indexed_document_id=UUID("00000000-0000-0000-0000-000000000410"),
        project_id=PROJECT_ID,
        artifact_type=ArtifactType.SOURCE_SYMBOL,
        artifact_id=RETRIEVED_SYMBOL_ID,
        semantic_text="function load_orders",
        source_snapshot_id=SNAPSHOT_ID,
        distance=0.1,
    )

    context = await service.build_context(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        diagnostic_report_id=REPORT_ID,
        retrieval_results=[retrieval_result],
    )

    assert context.diagnostic_report_id == REPORT_ID
    assert context.source_snapshot_id == SNAPSHOT_ID
    assert [event.event_id for event in context.events] == ["event-1"]
    assert [operation.operation_id for operation in context.operations] == [
        "operation-1"
    ]
    assert [symbol.relevance_origin for symbol in context.relevant_source_symbols] == [
        "case_source_link",
        "semantic_retrieval",
    ]
    reconstructed_repository.get_case_by_project_and_flow.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )
    diagnostic_repository.get_by_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        report_id=REPORT_ID,
    )
    source_intelligence_repository.get_symbol_by_project_and_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        symbol_id=RETRIEVED_SYMBOL_ID,
    )


@pytest.mark.asyncio
async def test_service_does_not_conflate_missing_case_with_repository_failure() -> None:
    missing_case_repository = SimpleNamespace(
        get_case_by_project_and_flow=AsyncMock(return_value=None)
    )
    failing_case_repository = SimpleNamespace(
        get_case_by_project_and_flow=AsyncMock(
            side_effect=RuntimeError("database unavailable")
        )
    )
    unused_dependency = SimpleNamespace()

    missing_service = DebugContextService(
        reconstructed_flow_repository=missing_case_repository,
        diagnostic_repository=unused_dependency,
        source_intelligence_service=unused_dependency,
        source_intelligence_repository=unused_dependency,
        source_link_repository=unused_dependency,
    )
    failing_service = DebugContextService(
        reconstructed_flow_repository=failing_case_repository,
        diagnostic_repository=unused_dependency,
        source_intelligence_service=unused_dependency,
        source_intelligence_repository=unused_dependency,
        source_link_repository=unused_dependency,
    )

    with pytest.raises(ReconstructedFlowCaseNotFoundError):
        await missing_service.build_context(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            diagnostic_report_id=REPORT_ID,
        )

    with pytest.raises(RuntimeError, match="database unavailable"):
        await failing_service.build_context(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            diagnostic_report_id=REPORT_ID,
        )


@pytest.mark.asyncio
async def test_service_does_not_conflate_missing_report_with_repository_failure() -> (
    None
):
    case_repository = SimpleNamespace(
        get_case_by_project_and_flow=AsyncMock(return_value=_case())
    )
    missing_report_repository = SimpleNamespace(get_by_id=AsyncMock(return_value=None))
    failing_report_repository = SimpleNamespace(
        get_by_id=AsyncMock(side_effect=RuntimeError("database unavailable"))
    )
    unused_dependency = SimpleNamespace()

    missing_service = DebugContextService(
        reconstructed_flow_repository=case_repository,
        diagnostic_repository=missing_report_repository,
        source_intelligence_service=unused_dependency,
        source_intelligence_repository=unused_dependency,
        source_link_repository=unused_dependency,
    )
    failing_service = DebugContextService(
        reconstructed_flow_repository=case_repository,
        diagnostic_repository=failing_report_repository,
        source_intelligence_service=unused_dependency,
        source_intelligence_repository=unused_dependency,
        source_link_repository=unused_dependency,
    )

    with pytest.raises(DiagnosticReportNotFoundError):
        await missing_service.build_context(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            diagnostic_report_id=REPORT_ID,
        )

    with pytest.raises(RuntimeError, match="database unavailable"):
        await failing_service.build_context(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            diagnostic_report_id=REPORT_ID,
        )


@pytest.mark.asyncio
async def test_service_translates_stale_report_identity_to_consistency_error() -> None:
    stale_payload = {
        **_report_payload(),
        "evidence_hash": "f" * 64,
    }
    service = DebugContextService(
        reconstructed_flow_repository=SimpleNamespace(
            get_case_by_project_and_flow=AsyncMock(return_value=_case())
        ),
        diagnostic_repository=SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=SimpleNamespace(
                    id=REPORT_ID,
                    report_payload=stale_payload,
                )
            )
        ),
        source_intelligence_service=SimpleNamespace(
            resolve_snapshot_by_source_version=AsyncMock(
                return_value=SnapshotResolution(
                    status="waiting_snapshot",
                    source_version_key=SOURCE_VERSION_KEY,
                    snapshot=None,
                )
            )
        ),
        source_intelligence_repository=SimpleNamespace(),
        source_link_repository=SimpleNamespace(
            get_by_project_and_flow_id=AsyncMock(return_value=None)
        ),
    )

    with pytest.raises(DebugContextConsistencyError, match="evidence_hash"):
        await service.build_context(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            diagnostic_report_id=REPORT_ID,
        )
