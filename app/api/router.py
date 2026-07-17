from fastapi import APIRouter

from app.features.ingestion.router import router as ingestion_router
from app.features.runtime_evidence.router import router as runtime_evidence_router
from app.features.source_intelligence.router import router as source_intelligence_router
from app.features.threadline_project.router import router as threadline_project_router


api_router = APIRouter()

api_router.include_router(ingestion_router)
api_router.include_router(runtime_evidence_router)
api_router.include_router(source_intelligence_router)
api_router.include_router(threadline_project_router)
