from fastapi import APIRouter

from app.features.ai_interaction.router import router as ai_interaction_router
from app.features.authentication.router import router as auth_router
from app.features.flow_diagnostics.router import router as flow_diagnostics_router
from app.features.flow_reconstruction.router import router as flow_reconstruction_router
from app.features.indexing_retrieval.router import router as indexing_retrieval_router
from app.features.ingestion.router import router as ingestion_router
from app.features.realtime.router import router as realtime_router
from app.features.runtime_evidence.router import router as runtime_evidence_router
from app.features.source_intelligence.router import router as source_intelligence_router
from app.features.source_linking.router import router as source_linking_router
from app.features.source_retrieval.websocket import router as source_retrieval_router
from app.features.threadline_project.router import router as threadline_project_router

api_router = APIRouter()

api_router.include_router(ingestion_router)
api_router.include_router(runtime_evidence_router)
api_router.include_router(source_intelligence_router)
api_router.include_router(source_linking_router)
api_router.include_router(threadline_project_router)
api_router.include_router(flow_reconstruction_router)
api_router.include_router(flow_diagnostics_router)
api_router.include_router(indexing_retrieval_router)
api_router.include_router(source_retrieval_router)
api_router.include_router(realtime_router)
api_router.include_router(ai_interaction_router)
api_router.include_router(auth_router)
