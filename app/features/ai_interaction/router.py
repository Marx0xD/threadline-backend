from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.common.schemas import ApiResponse
from app.features.ai_interaction.dependencies.depdency import (
    get_ai_analysis_service,
    get_debug_context_service,
)
from app.features.ai_interaction.exceptions import LLMInvalidResponseError
from app.features.ai_interaction.schemas import AIDebugAnalysis
from app.features.ai_interaction.service import AIAnalysisService
from app.features.debug_context.service import (
    DebugContextConsistencyError,
    DebugContextService,
    DiagnosticReportNotFoundError,
    ReconstructedFlowCaseNotFoundError,
    RelevantSourceSymbolNotFoundError,
)
from app.features.threadline_project.dependencies.project_ownership_dep import (
    OwnedInternalProjectIdDep,
)

router = APIRouter(
    prefix="/ai",
    tags=["ai"],
)


@router.post(
    "/projects/{project_id}/flows/{flow_id}/reports/{diagnostic_report_id}/analyze",
    response_model=ApiResponse[AIDebugAnalysis],
)
async def analyze_debug_context(
    project_id: OwnedInternalProjectIdDep,
    flow_id: str,
    diagnostic_report_id: UUID,
    debug_context_service: DebugContextService = Depends(get_debug_context_service),
    ai_analysis_service: AIAnalysisService = Depends(get_ai_analysis_service),
) -> ApiResponse:
    try:
        debug_context = await debug_context_service.build_context(
            project_id=project_id,
            flow_id=flow_id,
            diagnostic_report_id=diagnostic_report_id,
        )
        analysis = await ai_analysis_service.analyze(debug_context=debug_context)
        return ApiResponse(data=analysis)
    except (
        ReconstructedFlowCaseNotFoundError,
        DiagnosticReportNotFoundError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except DebugContextConsistencyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except LLMInvalidResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except (
        ReconstructedFlowCaseNotFoundError,
        DiagnosticReportNotFoundError,
        RelevantSourceSymbolNotFoundError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
