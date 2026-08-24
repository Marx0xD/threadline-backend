from scripts.flow_diagnostics_e2e import SCENARIO_NAMES, build_scenarios, verify_report

from app.features.flow_diagnostics.schemas import FlowDiagnosticReport
from app.features.ingestion.schemas import EventBatchRequest
from app.features.ingestion.validators import validate_event_batch


def _report_for(name: str) -> FlowDiagnosticReport:
    scenario = build_scenarios()[name]
    items = []
    for index, rule_id in enumerate(sorted(scenario.expected_rule_ids)):
        items.append({"item_id": f"item-{index}", "kind": "finding", "rule_id": rule_id, "rule_version": 1, "severity": "error", "title": rule_id, "description": rule_id, "evidence_references": [{"evidence_type": "runtime_event", "record_id": f"event-{index}"}]})
    return FlowDiagnosticReport.model_validate({
        "reconstructed_flow_case_id": "00000000-0000-0000-0000-000000000001",
        "project_id": "00000000-0000-0000-0000-00000000e2e1",
        "flow_id": scenario.flow_id,
        "reconstruction_version": 1,
        "diagnostic_ruleset_version": 1,
        "evidence_hash": "stable-hash",
        "availability": [{"context": "reconstruction", "availability": "available"}, {"context": "runtime_evidence", "availability": "available"}, {"context": "database", "availability": "unavailable" if name == "database_telemetry_unavailable" else "available"}],
        "summary": {"result": scenario.expected_result, "coverage": scenario.expected_coverage, "highest_severity": "error" if items else None, "finding_count": len(items), "observation_count": 0, "context_gap_count": 0},
        "items": items,
    })


def test_scenario_builders_are_deterministic_and_valid() -> None:
    first = build_scenarios()
    second = build_scenarios()
    assert tuple(first) == SCENARIO_NAMES
    assert [event.model_dump(mode="json") for scenario in first.values() for event in scenario.events] == [event.model_dump(mode="json") for scenario in second.values() for event in scenario.events]
    event_ids = [event.event_id for scenario in first.values() for event in scenario.events]
    assert len(event_ids) == len(set(event_ids))
    for scenario in first.values():
        validation = validate_event_batch(EventBatchRequest(events=list(scenario.events)))
        assert validation.valid, validation.errors


def test_verifier_accepts_each_declared_scenario_contract() -> None:
    for name in SCENARIO_NAMES:
        assert verify_report(build_scenarios()[name], _report_for(name)) == []


def test_verifier_reports_unexpected_rule() -> None:
    scenario = build_scenarios()["healthy_flow"]
    report = _report_for("http_500_exception").model_copy(update={"flow_id": scenario.flow_id})
    errors = verify_report(scenario, report)
    assert any(error.startswith("rules:") for error in errors)
