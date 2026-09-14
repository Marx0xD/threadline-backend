import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import AsyncSessionLocal
from app.features.flow_diagnostics.repository import FlowDiagnosticReportRepository
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.indexing_retrieval.artifact_loader import ArtifactLoader
from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.indexing_retrieval.indexing_pipeline import IndexingPipeline
from app.features.indexing_retrieval.indexing_service import (
    IndexingService,
)
from app.features.indexing_retrieval.repository import IndexedDocumentRepository
from app.features.indexing_retrieval.representations import (
    SemanticRepresentationBuilder,
)
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository
from app.features.source_intelligence.repository import SourceIntelligenceRepository
from app.workers.broker import broker
from app.features.indexing_retrieval.embedding_provider import get_embedding_service
from app.database.model_registry import import_all_models

import_all_models()


def build_indexing_pipeline(
    db: AsyncSession,
) -> IndexingPipeline:
    """
    Build the indexing pipeline and its database-scoped dependencies.

    Responsibilities:
    - create IndexingJobService
    - create ArtifactLoader and its repositories
    - create IndexingService and its dependencies
    - return IndexingPipeline
    """
    indexing_job_service = IndexingJobService(db)
    source_repository = SourceIntelligenceRepository(db)
    runtime_repository = RuntimeEvidenceRepository(db)
    diagnostic_repository = FlowDiagnosticReportRepository(db)
    flow_repository = ReconstructedFlowCaseRepository(db)

    artifact_loader = ArtifactLoader(
        source_repository=source_repository,
        runtime_repository=runtime_repository,
        diagnostic_repository=diagnostic_repository,
        flow_repository=flow_repository,
    )
    
    semantic_representation_builder = SemanticRepresentationBuilder()
    embedding_service = get_embedding_service()
    indexed_document_repository = IndexedDocumentRepository(db)
    indexing_service = IndexingService(
        builder=semantic_representation_builder,
        embedding_service= embedding_service,
        repository=indexed_document_repository,
        
    )
    
    return IndexingPipeline(
        job_service= indexing_job_service,
        artifact_loader = artifact_loader,
        indexing_service= indexing_service,
    )

@broker.task
async def process_indexing_job(
    job_id: str,
) -> None:
    """
    Taskiq entry point for one indexing job.

    Responsibilities:
    - open an AsyncSession
    - build the IndexingPipeline
    - call pipeline.process_job(job_id)
    """
    parsed_job_id = uuid.UUID(job_id)

    async with AsyncSessionLocal() as db:
        pipeline = build_indexing_pipeline(db)

        await pipeline.process_job(parsed_job_id)
