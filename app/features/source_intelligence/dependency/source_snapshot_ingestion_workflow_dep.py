from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.indexing_retrieval.indexing_dispatch import (
    IndexingJobDispatcher,
)
from app.features.indexing_retrieval.indexing_job_service import (
    IndexingJobService,
)
from app.features.source_intelligence.dependency.source_intellgence_dep import (
    SourceIntelligenceServiceDep,
)
from app.features.source_intelligence.ingestion_workflow import (
    SourceSnapshotIngestionWorkflow,
)
from app.features.source_linking.dependencies.source_linking_coordinator_dep import (
    SourceLinkingCoordinatorDep,
)


def get_source_snapshot_ingestion_workflow(
    source_snapshot_service: SourceIntelligenceServiceDep,
    source_linking_coordinator: SourceLinkingCoordinatorDep,
    db: AsyncSession = Depends(get_db_session),
) -> SourceSnapshotIngestionWorkflow:
    return SourceSnapshotIngestionWorkflow(
        source_snapshot_service=source_snapshot_service,
        source_linking_coordinator=source_linking_coordinator,
        indexing_job_dispatcher=IndexingJobDispatcher(
            IndexingJobService(db)
        ),
    )


SourceSnapshotIngestionWorkflowDep = Annotated[
    SourceSnapshotIngestionWorkflow,
    Depends(get_source_snapshot_ingestion_workflow),
]
