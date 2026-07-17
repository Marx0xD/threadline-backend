from typing import Annotated
from uuid import UUID
import json
from fastapi import APIRouter, Header, HTTPException, Path, Response, status

from app.common.schemas import ApiResponse
from app.features.source_intelligence.dependency.source_intellgence_dep import (
    SourceIntelligenceServiceDep,
)
from app.features.source_intelligence.schemas import (
    SourceSnapshotResponse,
    SourceSnapshotUploadRequest,
    SourceSnapshotUploadResponse,
)
from app.features.source_intelligence.service import (
    InvalidSourceSnapshotIngestionKeyError,
    SourceSnapshotServiceError,
)


router = APIRouter(prefix="/source-intelligence", tags=["Source Intelligence"])


@router.get(
    "/projects/{project_id}/snapshots/{snapshot_hash}",
    response_model=ApiResponse[SourceSnapshotResponse],
    status_code=status.HTTP_200_OK,
)
async def get_source_intelligence_snapshot(
    project_id: UUID,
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

    return ApiResponse(data=snapshot, message="Source snapshot retrieved")


@router.post(
    "/snapshots",
    response_model=ApiResponse[SourceSnapshotUploadResponse],
    status_code=status.HTTP_201_CREATED,
)
async def ingest_source_snapshot(
    payload: SourceSnapshotUploadRequest,
    service: SourceIntelligenceServiceDep,
    response: Response,
    ingestion_key: Annotated[
        str,
        Header(alias="X-Threadline-Ingestion-Key", min_length=1),
    ],
) -> ApiResponse[SourceSnapshotUploadResponse]:
 
    try:
        result = await service.ingest_snapshot_metadata(
            raw_ingestion_key=ingestion_key,
            payload=payload,
        )
    except InvalidSourceSnapshotIngestionKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked source snapshot ingestion key",
        ) from exc
    except SourceSnapshotServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to ingest source snapshot",
        ) from exc

    if result.status == "existing":
        response.status_code = status.HTTP_200_OK

    return ApiResponse(data=result, message="Source snapshot ingested")
