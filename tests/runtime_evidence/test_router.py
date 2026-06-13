from app.features.runtime_evidence.router import router
from app.features.runtime_evidence.schemas import (
    RuntimeEvidenceFlowSummary,
    RuntimeEvidenceItem,
)


def test_runtime_evidence_routes_have_list_response_contracts() -> None:
    routes_by_path = {route.path: route for route in router.routes}

    assert (
        routes_by_path["/runtime-evidence/recent"]
        .response_model.model_fields["data"]
        .annotation
        == list[RuntimeEvidenceFlowSummary]
    )
    assert (
        routes_by_path["/runtime-evidence/flows/{flow_id}/events"]
        .response_model.model_fields["data"]
        .annotation
        == list[RuntimeEvidenceItem]
    )
    assert (
        routes_by_path["/runtime-evidence/correlations/{correlation_id}/events"]
        .response_model.model_fields["data"]
        .annotation
        == list[RuntimeEvidenceItem]
    )
    assert (
        routes_by_path["/runtime-evidence/errors/{flow_id}/events"]
        .response_model.model_fields["data"]
        .annotation
        == list[RuntimeEvidenceItem]
    )


def test_runtime_evidence_routes_register_expected_paths() -> None:
    paths = {route.path for route in router.routes}

    assert paths == {
        "/runtime-evidence/recent",
        "/runtime-evidence/flows/{flow_id}/events",
        "/runtime-evidence/correlations/{correlation_id}/events",
        "/runtime-evidence/errors/{flow_id}/events",
    }
