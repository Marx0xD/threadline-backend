from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

from fastapi.testclient import TestClient

from app.features.ai_interaction.dependencies.depdency import (
    get_ai_analysis_service,
    get_debug_context_service,
)
from app.features.debug_context.service import DebugContextConsistencyError
from app.features.threadline_project.dependencies.project_ownership_dep import (
    get_owned_internal_project_id,
)
from app.main import app

PROJECT_ID = UUID("00000000-0000-0000-0000-000000000501")
REPORT_ID = UUID("00000000-0000-0000-0000-000000000502")


def test_mismatched_diagnostic_report_returns_http_409() -> None:
    debug_context_service = SimpleNamespace(
        build_context=AsyncMock(
            side_effect=DebugContextConsistencyError(
                "Diagnostic report evidence_hash does not match the reconstructed case"
            )
        )
    )
    ai_analysis_service = SimpleNamespace(analyze=AsyncMock())
    app.dependency_overrides[get_owned_internal_project_id] = lambda: PROJECT_ID
    app.dependency_overrides[get_debug_context_service] = (
        lambda: debug_context_service
    )
    app.dependency_overrides[get_ai_analysis_service] = lambda: ai_analysis_service

    try:
        response = TestClient(app).post(
            f"/api/v1/ai/projects/{PROJECT_ID}/flows/flow-1/"
            f"reports/{REPORT_ID}/analyze"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Diagnostic report evidence_hash does not match the reconstructed case"
    )
    debug_context_service.build_context.assert_awaited_once_with(
        project_id=PROJECT_ID,
        flow_id="flow-1",
        diagnostic_report_id=REPORT_ID,
    )
    ai_analysis_service.analyze.assert_not_awaited()
