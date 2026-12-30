from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.flow_diagnostics.analyzer import FlowDiagnosticAnalyzer
from app.features.flow_diagnostics.repository import FlowDiagnosticReportRepository
from app.features.flow_diagnostics.rules.evaluator import DiagnosticRuleEvaluator
from app.features.flow_diagnostics.service import FlowDiagnosticService
from app.features.flow_reconstruction.repository import ReconstructedFlowCaseRepository
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository

def get_flow_diagnostic_service(
    db: AsyncSession = Depends(get_db_session),
) -> FlowDiagnosticService:
    return FlowDiagnosticService(
        db=db,
        diagnostic_repository=FlowDiagnosticReportRepository(db),
        reconstructed_flow_repository=ReconstructedFlowCaseRepository(db),
        runtime_evidence_repository=RuntimeEvidenceRepository(db),
        analyzer=FlowDiagnosticAnalyzer(
            rule_evaluator=DiagnosticRuleEvaluator(),
        ),
    )


FlowDiagnosticServiceDep = Annotated[
    FlowDiagnosticService,
    Depends(get_flow_diagnostic_service)
]
