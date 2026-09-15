from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_dispatch import (
    IndexingJobDispatcher,
)
from app.features.source_intelligence.schemas import (
    SourceSnapshotBatchUploadRequest,
    SourceSnapshotBatchUploadResponse,
)
from app.features.source_intelligence.service import SourceSnapshotService
from app.features.source_linking.coordinator import SourceLinkingCoordinator


class SourceSnapshotIngestionWorkflow:
    """
    Persist source snapshots, then coordinate waiting source links.

    Snapshot persistence completes before source-link coordination begins.
    """

    def __init__(
        self,
        *,
        source_snapshot_service: SourceSnapshotService,
        source_linking_coordinator: SourceLinkingCoordinator,
        indexing_job_dispatcher: IndexingJobDispatcher,
    ) -> None:
        self.source_snapshot_service = source_snapshot_service
        self.source_linking_coordinator = source_linking_coordinator
        self.indexing_job_dispatcher = indexing_job_dispatcher

    async def ingest_snapshot_metadata_batch(
        self,
        *,
        raw_ingestion_key: str,
        payload: SourceSnapshotBatchUploadRequest,
    ) -> SourceSnapshotBatchUploadResponse:
        ingestion_result = (
            await self.source_snapshot_service.ingest_snapshot_metadata_batch(
                raw_ingestion_key=raw_ingestion_key,
                payload=payload,
            )
        )

        for symbol_id in ingestion_result.created_source_symbol_ids:
            await self.indexing_job_dispatcher.create_and_enqueue(
                project_id=ingestion_result.project_id,
                artifact_type=ArtifactType.SOURCE_SYMBOL,
                artifact_id=symbol_id,
                artifact_path=None,
            )

        coordinated_keys = set()

        for result_item in ingestion_result.response.results:
            source_version_key = result_item.source_version_key

            if source_version_key in coordinated_keys:
                continue

            coordinated_keys.add(source_version_key)

            await self.source_linking_coordinator.handle_source_snapshot_ready(
                project_id=ingestion_result.project_id,
                source_version_key=source_version_key,
            )

        return ingestion_result.response
