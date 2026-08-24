from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.features.flow_diagnostics.enums import (
    DiagnosticCoverage,
    DiagnosticResult,
    DiagnosticSeverity,
)
from app.features.flow_diagnostics.repository import (
    FlowDiagnosticReportConstraintError,
    FlowDiagnosticReportRepository,
)
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.threadline_project.models import ThreadlineProject


async def _create_project(db_session, *, name: str = "Diagnostics project"):
    project = ThreadlineProject(
        project_name=name,
        project_id=f"diagnostics-{uuid4()}",
    )
    db_session.add(project)
    await db_session.flush()
    return project


async def _create_case(
    db_session,
    *,
    project: ThreadlineProject,
    flow_id: str = "flow-1",
) -> ReconstructedFlowCase:
    case = ReconstructedFlowCase(
        project_id=project.id,
        flow_id=flow_id,
        terminal_state="completed",
        reconstruction_version=1,
        evidence_event_count=1,
        evidence_hash="case-evidence-hash",
        case_file={"request": {}, "timeline": []},
        case_metadata={},
    )
    db_session.add(case)
    await db_session.flush()
    return case


def _create_values(
    *,
    case: ReconstructedFlowCase,
    project: ThreadlineProject,
    evidence_hash: str = "a" * 64,
    reconstruction_version: int = 1,
    diagnostic_ruleset_version: int = 1,
    result: DiagnosticResult = DiagnosticResult.ISSUES_DETECTED,
    coverage: DiagnosticCoverage = DiagnosticCoverage.COMPLETE,
    highest_severity: DiagnosticSeverity | None = DiagnosticSeverity.ERROR,
    finding_count: int = 1,
) -> dict:
    return {
        "reconstructed_flow_case_id": case.id,
        "project_id": project.id,
        "flow_id": case.flow_id,
        "reconstruction_version": reconstruction_version,
        "diagnostic_ruleset_version": diagnostic_ruleset_version,
        "evidence_hash": evidence_hash,
        "result": result,
        "coverage": coverage,
        "highest_severity": highest_severity,
        "finding_count": finding_count,
        "observation_count": 2,
        "context_gap_count": 3,
        "report_payload": {
            "flow_id": case.flow_id,
            "summary": {"result": result.value, "finding_count": finding_count},
            "items": [],
        },
    }


@pytest.mark.asyncio
async def test_create_persists_diagnostic_report(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    values = _create_values(case=case, project=project)

    report = await FlowDiagnosticReportRepository(db_session).create(**values)

    assert report.id is not None
    for field in (
        "reconstructed_flow_case_id",
        "project_id",
        "flow_id",
        "reconstruction_version",
        "diagnostic_ruleset_version",
        "evidence_hash",
        "result",
        "coverage",
        "highest_severity",
        "finding_count",
        "observation_count",
        "context_gap_count",
        "report_payload",
    ):
        assert getattr(report, field) == values[field]


@pytest.mark.asyncio
async def test_report_payload_preserves_nested_evidence_references(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    values = _create_values(case=case, project=project)
    values["report_payload"] = {
        "items": [
            {
                "evidence_references": [
                    {
                        "evidence_type": "database_insight",
                        "record_id": "event-1",
                        "path": "raw_event.database.insights[0]",
                    }
                ]
            }
        ]
    }
    repository = FlowDiagnosticReportRepository(db_session)
    created = await repository.create(**values)

    fetched = await repository.get_by_id(
        project_id=project.id,
        report_id=created.id,
    )

    assert fetched is not None
    assert fetched.report_payload == values["report_payload"]


@pytest.mark.asyncio
async def test_get_by_id_returns_correct_report(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    repository = FlowDiagnosticReportRepository(db_session)
    created = await repository.create(**_create_values(case=case, project=project))

    fetched = await repository.get_by_id(
        project_id=project.id,
        report_id=created.id,
    )

    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.reconstructed_flow_case_id == case.id


@pytest.mark.asyncio
async def test_get_by_id_returns_none_for_missing_report(db_session) -> None:
    fetched = await FlowDiagnosticReportRepository(db_session).get_by_id(
        project_id=uuid4(),
        report_id=uuid4()
    )

    assert fetched is None


@pytest.mark.asyncio
async def test_get_by_id_does_not_return_another_projects_report(db_session) -> None:
    owner = await _create_project(db_session, name="Owner")
    other = await _create_project(db_session, name="Other")
    case = await _create_case(db_session, project=owner)
    repository = FlowDiagnosticReportRepository(db_session)
    created = await repository.create(**_create_values(case=case, project=owner))

    fetched = await repository.get_by_id(
        project_id=other.id,
        report_id=created.id,
    )

    assert fetched is None


@pytest.mark.asyncio
async def test_get_by_run_identity_returns_exact_report(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    repository = FlowDiagnosticReportRepository(db_session)
    values = _create_values(case=case, project=project)
    created = await repository.create(**values)

    fetched = await repository.get_by_run_identity(
        reconstructed_flow_case_id=case.id,
        reconstruction_version=values["reconstruction_version"],
        diagnostic_ruleset_version=values["diagnostic_ruleset_version"],
        evidence_hash=values["evidence_hash"],
    )

    assert fetched is not None
    assert fetched.id == created.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "identity_override",
    [
        {"evidence_hash": "b" * 64},
        {"reconstruction_version": 2},
        {"diagnostic_ruleset_version": 2},
    ],
    ids=["evidence-hash", "reconstruction-version", "ruleset-version"],
)
async def test_get_by_run_identity_returns_none_when_component_differs(
    db_session,
    identity_override: dict,
) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    repository = FlowDiagnosticReportRepository(db_session)
    values = _create_values(case=case, project=project)
    await repository.create(**values)
    identity = {
        "reconstructed_flow_case_id": case.id,
        "reconstruction_version": values["reconstruction_version"],
        "diagnostic_ruleset_version": values["diagnostic_ruleset_version"],
        "evidence_hash": values["evidence_hash"],
    }
    identity.update(identity_override)

    assert await repository.get_by_run_identity(**identity) is None


@pytest.mark.asyncio
async def test_get_latest_for_flow_returns_newest_created_at(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    repository = FlowDiagnosticReportRepository(db_session)
    older = await repository.create(
        **_create_values(case=case, project=project, evidence_hash="a" * 64)
    )
    newer = await repository.create(
        **_create_values(case=case, project=project, evidence_hash="b" * 64)
    )
    baseline = datetime(2026, 1, 1, tzinfo=UTC)
    older.created_at = baseline
    newer.created_at = baseline + timedelta(seconds=1)
    await db_session.flush()

    fetched = await repository.get_latest_for_flow(
        project_id=project.id,
        flow_id=case.flow_id,
    )

    assert fetched is not None
    assert fetched.id == newer.id


@pytest.mark.asyncio
async def test_get_latest_for_flow_is_scoped_by_project_and_flow(db_session) -> None:
    target_project = await _create_project(db_session, name="Target")
    other_project = await _create_project(db_session, name="Other")
    target_case = await _create_case(
        db_session, project=target_project, flow_id="target-flow"
    )
    other_flow_case = await _create_case(
        db_session, project=target_project, flow_id="other-flow"
    )
    other_project_case = await _create_case(
        db_session, project=other_project, flow_id="target-flow"
    )
    repository = FlowDiagnosticReportRepository(db_session)
    target = await repository.create(
        **_create_values(case=target_case, project=target_project)
    )
    other_flow = await repository.create(
        **_create_values(case=other_flow_case, project=target_project)
    )
    other_project_report = await repository.create(
        **_create_values(case=other_project_case, project=other_project)
    )
    baseline = datetime(2026, 1, 1, tzinfo=UTC)
    target.created_at = baseline
    other_flow.created_at = baseline + timedelta(seconds=1)
    other_project_report.created_at = baseline + timedelta(seconds=2)
    await db_session.flush()

    fetched = await repository.get_latest_for_flow(
        project_id=target_project.id,
        flow_id=target_case.flow_id,
    )

    assert fetched is not None
    assert fetched.id == target.id


@pytest.mark.asyncio
async def test_list_for_flow_is_newest_first_and_paginated(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    repository = FlowDiagnosticReportRepository(db_session)
    reports = [
        await repository.create(
            **_create_values(
                case=case,
                project=project,
                evidence_hash=character * 64,
            )
        )
        for character in ("a", "b", "c")
    ]
    baseline = datetime(2026, 1, 1, tzinfo=UTC)
    for index, report in enumerate(reports):
        report.created_at = baseline + timedelta(seconds=index)
    await db_session.flush()

    fetched = await repository.list_for_flow(
        project_id=project.id,
        flow_id=case.flow_id,
        limit=1,
        offset=1,
    )

    assert [report.id for report in fetched] == [reports[1].id]


@pytest.mark.asyncio
async def test_list_for_flow_is_scoped_by_project_and_flow(db_session) -> None:
    project = await _create_project(db_session, name="Target")
    other_project = await _create_project(db_session, name="Other")
    target_case = await _create_case(
        db_session, project=project, flow_id="target-flow"
    )
    other_flow_case = await _create_case(
        db_session, project=project, flow_id="other-flow"
    )
    other_project_case = await _create_case(
        db_session, project=other_project, flow_id="target-flow"
    )
    repository = FlowDiagnosticReportRepository(db_session)
    target = await repository.create(
        **_create_values(case=target_case, project=project)
    )
    await repository.create(
        **_create_values(case=other_flow_case, project=project)
    )
    await repository.create(
        **_create_values(case=other_project_case, project=other_project)
    )

    fetched = await repository.list_for_flow(
        project_id=project.id,
        flow_id="target-flow",
        limit=50,
        offset=0,
    )

    assert [report.id for report in fetched] == [target.id]


@pytest.mark.asyncio
async def test_list_for_project_is_scoped_newest_first_and_paginated(db_session) -> None:
    project = await _create_project(db_session, name="Target")
    other_project = await _create_project(db_session, name="Other")
    first_case = await _create_case(db_session, project=project, flow_id="flow-1")
    second_case = await _create_case(db_session, project=project, flow_id="flow-2")
    other_case = await _create_case(
        db_session, project=other_project, flow_id="flow-1"
    )
    repository = FlowDiagnosticReportRepository(db_session)
    first = await repository.create(
        **_create_values(case=first_case, project=project)
    )
    second = await repository.create(
        **_create_values(case=second_case, project=project)
    )
    other = await repository.create(
        **_create_values(case=other_case, project=other_project)
    )
    baseline = datetime(2026, 1, 1, tzinfo=UTC)
    first.created_at = baseline
    second.created_at = baseline + timedelta(seconds=1)
    other.created_at = baseline + timedelta(seconds=2)
    await db_session.flush()

    fetched = await repository.list_for_project(
        project_id=project.id,
        limit=1,
        offset=0,
    )

    assert [report.id for report in fetched] == [second.id]


@pytest.mark.asyncio
async def test_duplicate_run_identity_raises_constraint_error(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)
    repository = FlowDiagnosticReportRepository(db_session)
    values = _create_values(case=case, project=project)
    await repository.create(**values)

    with pytest.raises(FlowDiagnosticReportConstraintError):
        await repository.create(**values)

    await db_session.rollback()


@pytest.mark.asyncio
async def test_create_allows_null_highest_severity_for_no_findings(db_session) -> None:
    project = await _create_project(db_session)
    case = await _create_case(db_session, project=project)

    report = await FlowDiagnosticReportRepository(db_session).create(
        **_create_values(
            case=case,
            project=project,
            result=DiagnosticResult.NO_ISSUES_DETECTED,
            highest_severity=None,
            finding_count=0,
        )
    )

    assert report.result is DiagnosticResult.NO_ISSUES_DETECTED
    assert report.highest_severity is None
    assert report.finding_count == 0
