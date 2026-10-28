from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest

from app.features.flow_diagnostics.enums import (
    DiagnosticCoverage,
    DiagnosticResult,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.identity import DIAGNOSTIC_RULESET_VERSION
from app.features.flow_diagnostics.repository import FlowDiagnosticReportConstraintError
from app.features.flow_diagnostics.schemas import (
    FlowDiagnosticReport,
    PersistedFlowDiagnosticReport,
)
from app.features.flow_diagnostics.service import (
    FlowDiagnosticService,
    ReconstructedFlowCaseNotFoundError,
)

PROJECT_ID = UUID("00000000-0000-0000-0000-000000000123")
CASE_ID = UUID("00000000-0000-0000-0000-000000000456")
REPORT_ID = UUID("00000000-0000-0000-0000-000000000789")
OTHER_REPORT_ID = UUID("00000000-0000-0000-0000-000000000790")


def _report_payload(**overrides):
    payload = {
        "reconstructed_flow_case_id": str(CASE_ID),
        "project_id": str(PROJECT_ID),
        "flow_id": "flow-1",
        "reconstruction_version": 2,
        "diagnostic_ruleset_version": DIAGNOSTIC_RULESET_VERSION,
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
    payload.update(overrides)
    return payload


def _report(**overrides) -> FlowDiagnosticReport:
    return FlowDiagnosticReport.model_validate(_report_payload(**overrides))


def _case():
    return SimpleNamespace(
        id=CASE_ID,
        project_id=PROJECT_ID,
        flow_id="flow-1",
        reconstruction_version=2,
        evidence_hash="a" * 64,
        case_file={"request": {}, "timeline": []},
        terminal_state="completed",
    )


def _service(
    *,
    reconstructed_case=None,
    existing_report=None,
    runtime_events=None,
    analyzer_report=None,
    created_report=None,
):
    analyzer_output = analyzer_report or _report()
    created_report = created_report or SimpleNamespace(
        id=REPORT_ID,
        report_payload=analyzer_output.model_dump(mode="json"),
    )
    db = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
    diagnostic_repository = SimpleNamespace(
        get_by_run_identity=AsyncMock(return_value=existing_report),
        get_latest_for_flow=AsyncMock(),
        get_by_id=AsyncMock(),
        list_for_flow=AsyncMock(return_value=[]),
        list_for_project=AsyncMock(return_value=[]),
        create=AsyncMock(return_value=created_report),
    )
    reconstructed_repository = SimpleNamespace(
        get_case_by_project_and_flow=AsyncMock(return_value=reconstructed_case)
    )
    runtime_repository = SimpleNamespace(
        events_by_project_and_flow_id=AsyncMock(
            return_value=[] if runtime_events is None else runtime_events
        )
    )
    analyzer = SimpleNamespace(analyze=Mock(return_value=analyzer_output))
    service = FlowDiagnosticService(
        db=db,
        diagnostic_repository=diagnostic_repository,
        reconstructed_flow_repository=reconstructed_repository,
        runtime_evidence_repository=runtime_repository,
        analyzer=analyzer,
    )
    return (
        service,
        db,
        diagnostic_repository,
        reconstructed_repository,
        runtime_repository,
        analyzer,
    )


def _runtime_event_values() -> dict:
    return {
        "id": uuid4(),
        "sdk_name": "threadline-python",
        "sdk_version": "1.2.3",
        "received_at": datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        "event_id": "event-1",
        "event_kind": "database.query",
        "status": "error",
        "event_family": "database",
        "event_phase": "failed",
        "service_name": "orders-api",
        "environment": "test",
        "flow_id": "flow-1",
        "parent_flow_id": "parent-flow",
        "correlation_id": "correlation-1",
        "operation_id": "operation-1",
        "parent_operation_id": "operation-parent",
        "trace_id": "trace-1",
        "span_id": "span-1",
        "parent_span_id": "span-parent",
        "event_timestamp": datetime(2026, 1, 1, tzinfo=UTC),
        "duration_ms": 125,
        "transport": "http",
        "route": "/orders",
        "http_method": "POST",
        "http_url": "https://example.test/orders",
        "http_status_code": 500,
        "db_system": "postgresql",
        "db_driver": "asyncpg",
        "db_query_count": 3,
        "db_failed_query_count": 1,
        "db_total_duration_ms": 125,
        "db_slow_query_count": 1,
        "db_unique_fingerprint_count": 2,
        "db_repeated_fingerprint_count": 1,
        "has_error": True,
        "is_terminal": True,
        "is_custom_user_step": False,
        "error_type": "DatabaseError",
        "error_message": "query failed",
        "raw_event": {"database": {"insights": [{"severity": "WARNING"}]}},
        "classified_event": {"family": "database"},
        "indexed_fields": {"db.system": "postgresql"},
        "metadata_json": {"region": "test-1"},
        "project_id": PROJECT_ID,
        "ingestion_key_id": uuid4(),
        "source_version_key": uuid4(),
    }


@pytest.mark.asyncio
async def test_diagnose_flow_raises_when_reconstructed_case_missing() -> None:
    service, _, diagnostic_repository, _, runtime_repository, analyzer = _service()

    with pytest.raises(ReconstructedFlowCaseNotFoundError):
        await service.diagnose_flow(project_id=PROJECT_ID, flow_id="flow-1")

    diagnostic_repository.get_by_run_identity.assert_not_awaited()
    runtime_repository.events_by_project_and_flow_id.assert_not_awaited()
    analyzer.analyze.assert_not_called()


@pytest.mark.asyncio
async def test_diagnose_flow_reuses_exact_persisted_report() -> None:
    persisted = SimpleNamespace(id=REPORT_ID, report_payload=_report_payload())
    service, db, diagnostic_repository, _, runtime_repository, analyzer = _service(
        reconstructed_case=_case(), existing_report=persisted
    )

    result = await service.diagnose_flow(project_id=PROJECT_ID, flow_id="flow-1")

    assert result.report_id == REPORT_ID
    assert result.model_dump(exclude={"report_id"}) == _report().model_dump()
    analyzer.analyze.assert_not_called()
    runtime_repository.events_by_project_and_flow_id.assert_not_awaited()
    diagnostic_repository.create.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_diagnose_flow_computes_and_persists_new_report() -> None:
    event_values = _runtime_event_values()
    event = SimpleNamespace(**event_values)
    analyzed_report = _report()
    service, db, diagnostic_repository, _, runtime_repository, analyzer = _service(
        reconstructed_case=_case(),
        runtime_events=[event],
        analyzer_report=analyzed_report,
    )

    result = await service.diagnose_flow(project_id=PROJECT_ID, flow_id="flow-1")

    assert result.report_id == REPORT_ID
    assert result.model_dump(exclude={"report_id"}) == analyzed_report.model_dump()
    runtime_repository.events_by_project_and_flow_id.assert_awaited_once_with(
        project_id=PROJECT_ID, flow_id="flow-1"
    )
    analyzer.analyze.assert_called_once_with(
        reconstructed_flow_case_id=CASE_ID,
        project_id=PROJECT_ID,
        flow_id="flow-1",
        reconstruction_version=2,
        evidence_hash="a" * 64,
        case_file={"request": {}, "timeline": []},
        runtime_events=[event_values],
        terminal_state="completed",
    )
    diagnostic_repository.create.assert_awaited_once()
    db.commit.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_diagnose_flow_conflict_returns_existing_persisted_report_id() -> None:
    existing_report = SimpleNamespace(
        id=OTHER_REPORT_ID,
        report_payload=_report_payload(),
    )
    service, db, repository, *_ = _service(reconstructed_case=_case())
    repository.get_by_run_identity.side_effect = [None, existing_report]
    repository.create.side_effect = FlowDiagnosticReportConstraintError("conflict")

    result = await service.diagnose_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
    )

    assert result.report_id == OTHER_REPORT_ID
    assert result.model_dump(exclude={"report_id"}) == _report().model_dump()
    db.rollback.assert_awaited_once_with()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_diagnose_flow_uses_exact_current_run_identity() -> None:
    service, _, diagnostic_repository, _, _, _ = _service(reconstructed_case=_case())

    await service.diagnose_flow(project_id=PROJECT_ID, flow_id="flow-1")

    diagnostic_repository.get_by_run_identity.assert_awaited_once_with(
        reconstructed_flow_case_id=CASE_ID,
        reconstruction_version=2,
        diagnostic_ruleset_version=DIAGNOSTIC_RULESET_VERSION,
        evidence_hash="a" * 64,
    )


@pytest.mark.asyncio
async def test_get_runtime_events_converts_orm_events_to_plain_dicts() -> None:
    values = _runtime_event_values()
    service, _, _, _, runtime_repository, _ = _service(
        reconstructed_case=_case(), runtime_events=[SimpleNamespace(**values)]
    )

    result = await service._get_runtime_events(project_id=PROJECT_ID, flow_id="flow-1")

    assert result == [values]
    assert result[0]["raw_event"] is values["raw_event"]
    runtime_repository.events_by_project_and_flow_id.assert_awaited_once_with(
        project_id=PROJECT_ID, flow_id="flow-1"
    )


@pytest.mark.asyncio
async def test_get_runtime_events_preserves_successful_empty_result() -> None:
    service, _, _, _, _, _ = _service(reconstructed_case=_case())

    assert (
        await service._get_runtime_events(project_id=PROJECT_ID, flow_id="flow-1") == []
    )


@pytest.mark.asyncio
async def test_get_runtime_events_returns_none_for_repository_runtime_error() -> None:
    service, _, _, _, runtime_repository, _ = _service(reconstructed_case=_case())
    runtime_repository.events_by_project_and_flow_id.side_effect = RuntimeError(
        "runtime evidence unavailable"
    )

    assert (
        await service._get_runtime_events(project_id=PROJECT_ID, flow_id="flow-1")
        is None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [AttributeError("bad event"), TypeError("bad type")])
async def test_get_runtime_events_propagates_conversion_programming_errors(
    error: Exception,
) -> None:
    service, _, _, _, _, _ = _service(
        reconstructed_case=_case(), runtime_events=[object()]
    )
    service._runtime_event_to_dict = Mock(side_effect=error)

    with pytest.raises(type(error), match=str(error)):
        await service._get_runtime_events(project_id=PROJECT_ID, flow_id="flow-1")


@pytest.mark.asyncio
async def test_get_latest_report_returns_none_when_not_persisted() -> None:
    service, _, diagnostic_repository, _, _, analyzer = _service()
    diagnostic_repository.get_latest_for_flow.return_value = None

    result = await service.get_latest_report(project_id=PROJECT_ID, flow_id="flow-1")

    assert result is None
    analyzer.analyze.assert_not_called()


@pytest.mark.asyncio
async def test_get_latest_report_deserializes_persisted_report() -> None:
    service, _, diagnostic_repository, _, _, analyzer = _service()
    diagnostic_repository.get_latest_for_flow.return_value = SimpleNamespace(
        id=REPORT_ID,
        report_payload=_report_payload()
    )

    result = await service.get_latest_report(project_id=PROJECT_ID, flow_id="flow-1")

    assert result is not None
    assert result.report_id == REPORT_ID
    assert result.model_dump(exclude={"report_id"}) == _report().model_dump()
    diagnostic_repository.get_latest_for_flow.assert_awaited_once_with(
        project_id=PROJECT_ID, flow_id="flow-1"
    )
    analyzer.analyze.assert_not_called()


def test_deserialize_report_reconstructs_valid_schema() -> None:
    service, *_ = _service()

    result = service._deserialize_report(
        persisted_report=SimpleNamespace(
            id=REPORT_ID,
            report_payload=_report_payload(),
        )
    )

    assert isinstance(result, PersistedFlowDiagnosticReport)
    assert result.report_id == REPORT_ID
    assert result.reconstructed_flow_case_id == CASE_ID
    assert result.summary.result is DiagnosticResult.NO_ISSUES_DETECTED


def test_deserialize_report_preserves_summary_and_evidence_references() -> None:
    service, *_ = _service()
    payload = _report_payload(
        summary={
            "result": "issues_detected",
            "coverage": "partial",
            "highest_severity": "warning",
            "finding_count": 1,
            "observation_count": 0,
            "context_gap_count": 0,
        },
        items=[
            {
                "item_id": "database.slow_query:event-1:insight-0",
                "kind": "finding",
                "rule_id": "database.slow_query",
                "rule_version": 1,
                "severity": "warning",
                "title": "Slow query",
                "description": "The SDK reported a slow query.",
                "evidence_references": [
                    {
                        "evidence_type": "database_insight",
                        "record_id": "event-1",
                        "path": "raw_event.database.insights[0]",
                    }
                ],
            }
        ],
    )

    report = service._deserialize_report(
        persisted_report=SimpleNamespace(id=REPORT_ID, report_payload=payload)
    )

    assert report.summary.coverage is DiagnosticCoverage.PARTIAL
    assert report.summary.highest_severity is DiagnosticSeverity.WARNING
    reference = report.items[0].evidence_references[0]
    assert reference.record_id == "event-1"
    assert reference.path == "raw_event.database.insights[0]"


@pytest.mark.asyncio
async def test_persist_report_passes_complete_report_values() -> None:
    service, _, diagnostic_repository, _, _, _ = _service()
    report = _report(
        summary={
            "result": "issues_detected",
            "coverage": "partial",
            "highest_severity": "error",
            "finding_count": 1,
            "observation_count": 0,
            "context_gap_count": 0,
        },
        items=[
            {
                "item_id": "rule-1:event-1",
                "kind": "finding",
                "rule_id": "rule-1",
                "rule_version": 1,
                "severity": "error",
                "title": "Finding",
                "description": "A deterministic finding.",
                "evidence_references": [
                    {"evidence_type": "runtime_event", "record_id": "event-1"}
                ],
            }
        ],
    )

    persisted = await service._persist_report(report=report)

    assert persisted is diagnostic_repository.create.return_value
    diagnostic_repository.create.assert_awaited_once_with(
        reconstructed_flow_case_id=CASE_ID,
        project_id=PROJECT_ID,
        flow_id="flow-1",
        reconstruction_version=2,
        diagnostic_ruleset_version=DIAGNOSTIC_RULESET_VERSION,
        evidence_hash="a" * 64,
        result=DiagnosticResult.ISSUES_DETECTED,
        coverage=DiagnosticCoverage.PARTIAL,
        highest_severity=DiagnosticSeverity.ERROR,
        finding_count=1,
        observation_count=0,
        context_gap_count=0,
        report_payload=report.model_dump(mode="json"),
    )
    stored_payload = diagnostic_repository.create.await_args.kwargs["report_payload"]
    assert "report_id" not in stored_payload


@pytest.mark.asyncio
async def test_get_report_by_id_returns_deserialized_project_report() -> None:
    service, _, repository, *_ = _service()
    report_id = uuid4()
    repository.get_by_id.return_value = SimpleNamespace(
        id=report_id,
        report_payload=_report_payload()
    )

    result = await service.get_report_by_id(
        project_id=PROJECT_ID,
        report_id=report_id,
    )

    assert result is not None
    assert result.report_id == report_id
    assert result.model_dump(exclude={"report_id"}) == _report().model_dump()
    repository.get_by_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        report_id=report_id,
    )


@pytest.mark.asyncio
async def test_get_report_by_id_returns_none_when_missing_or_cross_project() -> None:
    service, _, repository, *_ = _service()
    repository.get_by_id.return_value = None

    result = await service.get_report_by_id(
        project_id=PROJECT_ID,
        report_id=uuid4(),
    )

    assert result is None
    # Project scoping is passed into the repository query, so a report owned by
    # another project is indistinguishable from a missing report.
    assert repository.get_by_id.await_args.kwargs["project_id"] == PROJECT_ID


@pytest.mark.asyncio
async def test_list_reports_for_flow_deserializes_in_repository_order() -> None:
    service, _, repository, *_ = _service()
    second_payload = _report_payload(evidence_hash="b" * 64)
    repository.list_for_flow.return_value = [
        SimpleNamespace(id=REPORT_ID, report_payload=_report_payload()),
        SimpleNamespace(id=OTHER_REPORT_ID, report_payload=second_payload),
    ]

    result = await service.list_reports_for_flow(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        limit=20,
        offset=5,
    )

    assert [report.evidence_hash for report in result] == ["a" * 64, "b" * 64]
    assert [report.report_id for report in result] == [REPORT_ID, OTHER_REPORT_ID]
    repository.list_for_flow.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        limit=20,
        offset=5,
    )


@pytest.mark.asyncio
async def test_list_reports_for_flow_returns_empty_list() -> None:
    service, _, repository, *_ = _service()
    repository.list_for_flow.return_value = []

    assert (
        await service.list_reports_for_flow(
            project_id=PROJECT_ID,
            flow_id="flow-1",
            limit=50,
            offset=0,
        )
        == []
    )


@pytest.mark.asyncio
async def test_list_reports_for_project_deserializes_payloads() -> None:
    service, _, repository, *_ = _service()
    repository.list_for_project.return_value = [
        SimpleNamespace(id=REPORT_ID, report_payload=_report_payload())
    ]

    result = await service.list_reports_for_project(
        project_id=PROJECT_ID,
        limit=10,
        offset=2,
    )

    assert [report.report_id for report in result] == [REPORT_ID]
    assert result[0].model_dump(exclude={"report_id"}) == _report().model_dump()
    repository.list_for_project.assert_awaited_once_with(
        project_id=PROJECT_ID,
        limit=10,
        offset=2,
    )


@pytest.mark.asyncio
async def test_list_reports_for_project_returns_empty_list() -> None:
    service, _, repository, *_ = _service()
    repository.list_for_project.return_value = []

    assert (
        await service.list_reports_for_project(
            project_id=PROJECT_ID,
            limit=50,
            offset=0,
        )
        == []
    )
