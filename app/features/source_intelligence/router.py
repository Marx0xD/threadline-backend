from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, status

from app.common.schemas import ApiResponse
from app.features.source_intelligence.dependency.source_intellgence_dep import (
    SourceIntelligenceServiceDep,
)
from app.features.source_intelligence.dependency.source_snapshot_ingestion_workflow_dep import (
    SourceSnapshotIngestionWorkflowDep,
)
from app.features.source_intelligence.schemas import (
    SourceSnapshotBatchUploadRequest,
    SourceSnapshotBatchUploadResponse,
    SourceSnapshotResponse,
)
from app.features.source_intelligence.service import (
    InvalidSourceSnapshotIngestionKeyError,
    SourceSnapshotServiceError,
    SourceVersionConflictError,
)
from app.features.threadline_project.dependencies.project_ownership_dep import (
    OwnedInternalProjectIdDep,
)
from app.features.threadline_project.dependencies.ingestion_key_auth import (
    HTTPIngestionKeyDep,
)

router = APIRouter(prefix="/source-intelligence", tags=["Source Intelligence"])


@router.get(
    "/projects/{project_id}/snapshots/{snapshot_hash}",
    response_model=ApiResponse[SourceSnapshotResponse],
    status_code=status.HTTP_200_OK,
)
async def get_source_intelligence_snapshot(
    project_id: OwnedInternalProjectIdDep,
    snapshot_hash: Annotated[str, Path(pattern=r"^[0-9a-fA-F]{64}$")],
    service: SourceIntelligenceServiceDep,
) -> ApiResponse[SourceSnapshotResponse]:
    try:
        snapshot = await service.get_snapshot_by_project_id_and_hash(
            project_id=project_id,
            snapshot_hash=snapshot_hash.lower(),
        )
    except SourceSnapshotServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve source snapshot",
        ) from exc

    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source snapshot not found",
        )

    return ApiResponse(
        data=SourceSnapshotResponse.model_validate(snapshot),
        message="Source snapshot retrieved",
    )


@router.post(
    "/snapshots",
    response_model=ApiResponse[SourceSnapshotBatchUploadResponse],
    status_code=status.HTTP_200_OK,
)
async def ingest_source_snapshots(
    payload: SourceSnapshotBatchUploadRequest,
    ingestion_key: HTTPIngestionKeyDep,
    workflow: SourceSnapshotIngestionWorkflowDep,
) -> ApiResponse[SourceSnapshotBatchUploadResponse]:
    try:
        result = await workflow.ingest_snapshot_metadata_batch(
            raw_ingestion_key=ingestion_key,
            payload=payload,
        )
    except InvalidSourceSnapshotIngestionKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked source snapshot ingestion key",
        ) from exc
    except SourceVersionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SourceSnapshotServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to ingest source snapshot",
        ) from exc

    return ApiResponse(data=result, message="Source snapshots ingested")
