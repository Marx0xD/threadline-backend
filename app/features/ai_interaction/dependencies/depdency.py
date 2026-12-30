from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.ai_interaction.config import get_ai_settings
from app.features.ai_interaction.LLMProvider.LiteLLMProvider import (
    LiteLLMProvider,
)
from app.features.ai_interaction.prompt_builder import PromptBuilder
from app.features.ai_interaction.service import AIAnalysisService
from app.features.debug_context.service import DebugContextService
from app.features.flow_diagnostics.repository import (
    FlowDiagnosticReportRepository,
)
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.source_intelligence.repository import (
    SourceIntelligenceRepository,
)
from app.features.source_intelligence.service import (
    SourceIntelligenceService,
)
from app.features.source_linking.repository import (
    SourceLinkRepository,
)


def get_reconstructed_flow_repository(
    db: AsyncSession = Depends(get_db_session),
) -> ReconstructedFlowCaseRepository:
    return ReconstructedFlowCaseRepository(db)


def get_diagnostic_report_repository(
    db: AsyncSession = Depends(get_db_session),
) -> FlowDiagnosticReportRepository:
    return FlowDiagnosticReportRepository(db)


def get_source_intelligence_service(
    db: AsyncSession = Depends(get_db_session),
) -> SourceIntelligenceService:
    return SourceIntelligenceService(db)


def get_source_intelligence_repository(
    db: AsyncSession = Depends(get_db_session),
) -> SourceIntelligenceRepository:
    return SourceIntelligenceRepository(db)


def get_source_link_repository(
    db: AsyncSession = Depends(get_db_session),
) -> SourceLinkRepository:
    return SourceLinkRepository(db)


def get_debug_context_service(
    reconstructed_flow_repository: ReconstructedFlowCaseRepository = Depends(
        get_reconstructed_flow_repository
    ),
    diagnostic_repository: FlowDiagnosticReportRepository = Depends(
        get_diagnostic_report_repository
    ),
    source_intelligence_service: SourceIntelligenceService = Depends(
        get_source_intelligence_service
    ),
    source_intelligence_repository: SourceIntelligenceRepository = Depends(
        get_source_intelligence_repository
    ),
    source_link_repository: SourceLinkRepository = Depends(
        get_source_link_repository
    ),
) -> DebugContextService:
    return DebugContextService(
        reconstructed_flow_repository=reconstructed_flow_repository,
        diagnostic_repository=diagnostic_repository,
        source_intelligence_service=source_intelligence_service,
        source_intelligence_repository=source_intelligence_repository,
        source_link_repository=source_link_repository,
    )


def get_ai_analysis_service() -> AIAnalysisService:
    settings = get_ai_settings()

    provider = LiteLLMProvider(
        settings=settings,
    )

    prompt_builder = PromptBuilder()

    return AIAnalysisService(
        provider=provider,
        prompt_builder=prompt_builder,
    )
