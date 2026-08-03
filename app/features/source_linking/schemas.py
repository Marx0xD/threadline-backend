import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SourceLinkResponseBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SourceSnapshotResponse(SourceLinkResponseBase):
    id: uuid.UUID
    project_id: uuid.UUID
    snapshot_hash: str
    head_commit: str | None
    is_dirty: bool
    created_at: datetime


class SourceFileResponse(SourceLinkResponseBase):
    id: uuid.UUID
    relative_path: str
    file_hash: str
    language: str
    parse_status: str
    error: str | None
    source_snapshot_id: uuid.UUID


class SourceRouteResponse(SourceLinkResponseBase):
    id: uuid.UUID
    method: str
    path: str
    handler: str | None
    start_line: int | None
    end_line: int | None
    source_file_id: uuid.UUID


class SourceSymbolResponse(SourceLinkResponseBase):
    id: uuid.UUID
    symbol_type: str
    name: str
    qualified_name: str | None
    start_line: int | None
    end_line: int | None
    source_file_id: uuid.UUID


class SourceLinkResponse(SourceLinkResponseBase):
    id: uuid.UUID
    project_id: uuid.UUID
    reconstructed_flow_case_id: uuid.UUID
    source_version_key: uuid.UUID | None
    source_snapshot_id: uuid.UUID | None
    status: str
    matched_source_file_id: uuid.UUID | None
    matched_source_route_id: uuid.UUID | None
    matched_source_symbol_id: uuid.UUID | None
    start_line: int | None
    end_line: int | None
    runtime_clues: dict[str, str | None]
    clues_used: list[str]
    candidates: list[dict[str, str | None]]
    source_snapshot: SourceSnapshotResponse | None
    matched_source_file: SourceFileResponse | None
    matched_source_route: SourceRouteResponse | None
    matched_source_symbol: SourceSymbolResponse | None
    created_at: datetime
    updated_at: datetime
