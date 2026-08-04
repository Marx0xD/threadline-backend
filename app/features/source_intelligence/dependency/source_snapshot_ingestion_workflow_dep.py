from typing import Annotated

from fastapi import Depends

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
) -> SourceSnapshotIngestionWorkflow:
    return SourceSnapshotIngestionWorkflow(
        source_snapshot_service=source_snapshot_service,
        source_linking_coordinator=source_linking_coordinator,
    )


SourceSnapshotIngestionWorkflowDep = Annotated[
    SourceSnapshotIngestionWorkflow,
    Depends(get_source_snapshot_ingestion_workflow),
]
