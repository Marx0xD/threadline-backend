"""Deterministic Flow Diagnostics vertical-slice scenarios.

Run with ``python -m scripts.flow_diagnostics_e2e seed all``.  This is a
development utility: it creates one dedicated project/key and replaces only
the scenario-owned rows on every seed.
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import delete, select

from app.database.session import AsyncSessionLocal
from app.features.flow_diagnostics.dependencies.flow_diagnostic_dep import get_flow_diagnostic_service
from app.features.flow_diagnostics.enums import DiagnosticCoverage, DiagnosticResult
from app.features.flow_diagnostics.schemas import FlowDiagnosticReport
from app.features.flow_reconstruction.dependencies.flow_reconstruction_service_dep import get_flow_reconstruction_service
from app.features.flow_reconstruction.dependencies.flow_reconstructor_dep import get_flow_reconstructor
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.ingestion.models import RawRuntimeEvent
from app.features.ingestion.schemas import EventBatchRequest, ThreadlineEvent
from app.features.ingestion.service import IngestionService
from app.features.runtime_evidence.dependencies.runtime_evidence_service_dep import run_time_dep_service
from app.features.source_linking.dependencies.source_linking_coordinator_dep import get_source_linking_coordinator
from app.features.threadline_project.models import ThreadlineIngestionKey, ThreadlineProject
from app.features.threadline_project.utils.hash_ingestion_key import generate_hash_ingestion_key
from app.main import app

PROJECT_UUID = UUID("00000000-0000-0000-0000-00000000e2e1")
KEY_UUID = UUID("00000000-0000-0000-0000-00000000e2e2")
PUBLIC_PROJECT_ID = "flow-diagnostics-e2e"
PROJECT_KEY = "tl_dev_flow_diagnostics_e2e_key"
BASE_TIME = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
SERVICE_NAME = "threadline-e2e-api"
ENVIRONMENT = "development"


@dataclass(frozen=True)
class Scenario:
    name: str
    flow_id: str
    events: tuple[ThreadlineEvent, ...]
    expected_result: DiagnosticResult
    expected_coverage: DiagnosticCoverage
    expected_rule_ids: frozenset[str]
    forbidden_rule_ids: frozenset[str] = frozenset()


def _event(name: str, index: int, **values: Any) -> ThreadlineEvent:
    flow_id = f"fd-e2e-{name}"
    data: dict[str, Any] = {
        "event_id": f"fd-e2e-{name}-{index:02d}",
        "timestamp": BASE_TIME + timedelta(minutes=list(SCENARIO_NAMES).index(name), seconds=index),
        "service_name": SERVICE_NAME,
        "environment": ENVIRONMENT,
        "flow_id": flow_id,
        "correlation_id": f"fd-e2e-correlation-{name}",
        "route": f"/e2e/{name}",
        "transport": "http",
        "request": {"method": "GET", "url": f"https://e2e.threadline.test/e2e/{name}"},
    }
    data.update(values)
    return ThreadlineEvent(**data)


SCENARIO_NAMES = (
    "healthy_flow",
    "http_500_exception",
    "database_pathologies",
    "incomplete_flow",
    "database_telemetry_unavailable",
)


def build_scenarios() -> dict[str, Scenario]:
    healthy = "healthy_flow"
    failure = "http_500_exception"
    database = "database_pathologies"
    incomplete = "incomplete_flow"
    unavailable = "database_telemetry_unavailable"
    insights = [
        {"insight_type": "SLOW_QUERY", "message": "Deterministic slow query", "severity": "WARNING", "query": "SELECT * FROM orders", "duration": 275.0},
        {"insight_type": "REPEATED_QUERY", "message": "Deterministic repeated query", "severity": "WARNING", "query": "SELECT * FROM items WHERE order_id = ?", "count": 8},
        {"insight_type": "POSSIBLE_N_PLUS_ONE", "message": "Deterministic N+1 candidate", "severity": "WARNING", "query": "SELECT * FROM items WHERE order_id = ?", "count": 8},
    ]
    return {
        healthy: Scenario(healthy, f"fd-e2e-{healthy}", (
            _event(healthy, 0, event_kind="http.request.started", status="started"),
            _event(healthy, 1, event_kind="db.summary.completed", status="completed", request=None, operation_id="fd-e2e-op-healthy-db", database={"mode": "summary", "summary": {"query_count": 1, "total_duration_ms": 5.0}}),
            _event(healthy, 2, event_kind="http.request.completed", status="completed", metadata={"status_code": 200}),
        ), DiagnosticResult.NO_ISSUES_DETECTED, DiagnosticCoverage.COMPLETE, frozenset()),
        failure: Scenario(failure, f"fd-e2e-{failure}", (
            _event(failure, 0, event_kind="http.request.started", status="started"),
            _event(failure, 1, event_kind="application.exception", status="failed", request=None, error={"type": "RuntimeError", "message": "Deterministic failure"}),
            _event(failure, 2, event_kind="http.request.failed", status="failed", metadata={"status_code": 500}, error={"type": "RuntimeError", "message": "Deterministic failure"}),
        ), DiagnosticResult.ISSUES_DETECTED, DiagnosticCoverage.LIMITED, frozenset({"http.failed_completion", "error.captured_exception"}), frozenset({"database.slow_query", "database.repeated_query", "database.n_plus_one_candidate"})),
        database: Scenario(database, f"fd-e2e-{database}", (
            _event(database, 0, event_kind="http.request.started", status="started"),
            _event(database, 1, event_kind="db.summary.completed", status="completed", request=None, operation_id="fd-e2e-op-database-summary", database={"mode": "summary", "summary": {"query_count": 8, "total_duration_ms": 300.0, "slow_query_count": 1, "repeated_fingerprint_count": 1, "insights": insights}}),
            _event(database, 2, event_kind="http.request.completed", status="completed", metadata={"status_code": 200}),
        ), DiagnosticResult.ISSUES_DETECTED, DiagnosticCoverage.COMPLETE, frozenset({"database.slow_query", "database.repeated_query", "database.n_plus_one_candidate"})),
        incomplete: Scenario(incomplete, f"fd-e2e-{incomplete}", (
            _event(incomplete, 0, event_kind="http.request.started", status="started"),
        ), DiagnosticResult.ISSUES_DETECTED, DiagnosticCoverage.LIMITED, frozenset({"flow.incomplete", "http.missing_request_completion"})),
        unavailable: Scenario(unavailable, f"fd-e2e-{unavailable}", (
            _event(unavailable, 0, event_kind="http.request.started", status="started"),
            _event(unavailable, 1, event_kind="http.request.completed", status="completed", metadata={"status_code": 200}),
        ), DiagnosticResult.NO_ISSUES_DETECTED, DiagnosticCoverage.LIMITED, frozenset(), frozenset({"database.failed_operation", "database.slow_query", "database.repeated_query", "database.n_plus_one_candidate"})),
    }


def verify_report(scenario: Scenario, report: FlowDiagnosticReport) -> list[str]:
    errors: list[str] = []
    rule_ids = {item.rule_id for item in report.items}
    if report.flow_id != scenario.flow_id:
        errors.append(f"flow_id: expected {scenario.flow_id}, got {report.flow_id}")
    if report.summary.result is not scenario.expected_result:
        errors.append(f"result: expected {scenario.expected_result.value}, got {report.summary.result.value}")
    if report.summary.coverage is not scenario.expected_coverage:
        errors.append(f"coverage: expected {scenario.expected_coverage.value}, got {report.summary.coverage.value}")
    if rule_ids != scenario.expected_rule_ids:
        errors.append(f"rules: expected {sorted(scenario.expected_rule_ids)}, got {sorted(rule_ids)}")
    forbidden = rule_ids & scenario.forbidden_rule_ids
    if forbidden:
        errors.append(f"forbidden rules present: {sorted(forbidden)}")
    for item in report.items:
        if not item.evidence_references:
            errors.append(f"{item.rule_id}: missing evidence references")
    if scenario.name == "database_telemetry_unavailable":
        database_context = next((entry for entry in report.availability if entry.context.value == "database"), None)
        if database_context is None or database_context.availability.value != "unavailable":
            errors.append("database context was not unavailable")
    return errors


async def _ensure_project(session: Any) -> None:
    async with session.begin():
        project = await session.get(ThreadlineProject, PROJECT_UUID)
        if project is None:
            public_match = await session.scalar(select(ThreadlineProject).where(ThreadlineProject.project_id == PUBLIC_PROJECT_ID))
            if public_match is not None:
                raise RuntimeError(f"public project id {PUBLIC_PROJECT_ID!r} belongs to another project")
            session.add(ThreadlineProject(id=PROJECT_UUID, project_name="Flow Diagnostics E2E", project_id=PUBLIC_PROJECT_ID))
        key = await session.get(ThreadlineIngestionKey, KEY_UUID)
        if key is None:
            key = ThreadlineIngestionKey(id=KEY_UUID, project_id_fk=PROJECT_UUID, key_name="Flow Diagnostics E2E", key_prefix=PROJECT_KEY[:16], key_hash=generate_hash_ingestion_key(PROJECT_KEY))
            session.add(key)
        else:
            key.key_prefix = PROJECT_KEY[:16]
            key.key_hash = generate_hash_ingestion_key(PROJECT_KEY)
            key.revoked_at = None


async def _clean(session: Any, scenarios: list[Scenario]) -> None:
    flow_ids = [scenario.flow_id for scenario in scenarios]
    async with session.begin():
        await session.execute(delete(ReconstructedFlowCase).where(ReconstructedFlowCase.project_id == PROJECT_UUID, ReconstructedFlowCase.flow_id.in_(flow_ids)))
        await session.execute(delete(RawRuntimeEvent).where(RawRuntimeEvent.project_id == PROJECT_UUID, RawRuntimeEvent.flow_id.in_(flow_ids)))


async def _api_report(scenario: Scenario) -> FlowDiagnosticReport:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://threadline-e2e") as client:
        response = await client.get(f"/api/v1/flow-diagnostics/projects/{PUBLIC_PROJECT_ID}/flows/{scenario.flow_id}/latest")
    if response.status_code != 200:
        raise RuntimeError(f"diagnostics API returned {response.status_code}: {response.text}")
    return FlowDiagnosticReport.model_validate(response.json()["data"])


def _print_result(scenario: Scenario, errors: list[str], stages: tuple[str, ...]) -> None:
    print(f"\n{scenario.name}\n")
    for stage in stages:
        print(f"{stage:<16} PASS")
    print("rules:")
    for rule_id in sorted(scenario.expected_rule_ids):
        print(f"  {rule_id:<38} {'FAIL' if any(rule_id in error for error in errors) else 'PASS'}")
    print(f"evidence references         {'FAIL' if any('evidence' in error for error in errors) else 'PASS'}")
    for error in errors:
        print(f"  ERROR: {error}")


async def seed(names: list[str]) -> bool:
    scenarios = build_scenarios()
    selected = [scenarios[name] for name in names]
    ok = True
    async with AsyncSessionLocal() as session:
        await _ensure_project(session)
        await _clean(session, selected)
        reconstructor = get_flow_reconstructor(
            source_linking_coordinator=get_source_linking_coordinator(session),
            flow_diagnostic_service=get_flow_diagnostic_service(session),
            runtime_evidence_service=run_time_dep_service(session),
            flow_case_service=get_flow_reconstruction_service(session),
        )
        for scenario in selected:
            ack = await IngestionService(session).ingest_batch(EventBatchRequest(project_key=PROJECT_KEY, events=list(scenario.events)))
            if not ack.accepted:
                raise RuntimeError(f"{scenario.name} ingestion failed: {ack.errors}")
            case = await reconstructor.reconstruct_flow(project_id=PROJECT_UUID, flow_id=scenario.flow_id)
            if case.flow_id != scenario.flow_id:
                raise RuntimeError(f"{scenario.name} reconstruction returned the wrong flow")
            report = await _api_report(scenario)
            errors = verify_report(scenario, report)
            _print_result(scenario, errors, ("ingestion", "reconstruction", "diagnostics", "api read"))
            ok = not errors and ok
    return ok


async def verify(names: list[str]) -> bool:
    scenarios = build_scenarios()
    ok = True
    for name in names:
        scenario = scenarios[name]
        report = await _api_report(scenario)
        errors = verify_report(scenario, report)
        _print_result(scenario, errors, ("api read", "diagnostics"))
        ok = not errors and ok
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("seed", "verify"))
    parser.add_argument("scenario", choices=(*SCENARIO_NAMES, "all"))
    args = parser.parse_args()
    names = list(SCENARIO_NAMES) if args.scenario == "all" else [args.scenario]
    succeeded = asyncio.run(seed(names) if args.command == "seed" else verify(names))
    raise SystemExit(0 if succeeded else 1)


if __name__ == "__main__":
    main()
