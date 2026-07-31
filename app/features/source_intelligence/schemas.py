from __future__ import annotations

import re
from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from app.features.source_intelligence.models import SourceSnapshot
from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

HASH_PATTERN = r"^[0-9a-fA-F]{64}$"
COMMIT_PATTERN = r"^[0-9a-fA-F]{40,64}$"
WINDOWS_ABSOLUTE_PATH_PATTERN = re.compile(r"^[A-Za-z]:[\\/]")


class SourcePayloadBase(BaseModel):
    """
    Base configuration for source intelligence payloads.

    Unknown fields are rejected so local-only fields such as:
    - repo_root
    - file_path
    - source content

    cannot accidentally enter the backend payload.
    """

    model_config = ConfigDict(extra="forbid")


class SourceLocationPayload(SourcePayloadBase):
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_line_range(self) -> "SourceLocationPayload":
        if (
            self.start_line is not None
            and self.end_line is not None
            and self.end_line < self.start_line
        ):
            raise ValueError("end_line cannot be before start_line")

        return self


class SourceSymbolPayload(SourceLocationPayload):
    symbol_type: str = Field(
        min_length=1,
        max_length=100,
        validation_alias=AliasChoices("kind", "symbol_type"),
    )
    name: str = Field(min_length=1, max_length=500)
    qualified_name: str | None = Field(default=None, max_length=1000)


class SourceRoutePayload(SourceLocationPayload):
    http_method: str = Field(
        min_length=1,
        max_length=20,
        validation_alias=AliasChoices("method", "http_method"),
    )
    route_path: str = Field(
        min_length=1,
        max_length=2000,
        validation_alias=AliasChoices("path", "route_path"),
    )
    handler_name: str | None = Field(
        default=None,
        max_length=1000,
        validation_alias=AliasChoices("handler", "handler_name"),
    )

    @field_validator("http_method")
    @classmethod
    def normalize_http_method(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("route_path")
    @classmethod
    def normalize_route_path(cls, value: str) -> str:
        normalized = value.strip()

        if not normalized.startswith("/"):
            raise ValueError("route path must start with '/'")

        return normalized


class SourceFilePayload(SourcePayloadBase):
    relative_path: str = Field(min_length=1, max_length=4000)
    file_hash: str = Field(pattern=HASH_PATTERN)
    language: str = Field(min_length=1, max_length=100)
    parse_status: str = Field(min_length=1, max_length=100)
    error: str | None = None

    symbols: list[SourceSymbolPayload] = Field(default_factory=list)
    routes: list[SourceRoutePayload] = Field(default_factory=list)

    @field_validator("file_hash")
    @classmethod
    def normalize_file_hash(cls, value: str) -> str:
        return value.lower()

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        normalized = value.strip().replace("\\", "/")

        if not normalized:
            raise ValueError("relative_path cannot be empty")

        if normalized.startswith("/") or WINDOWS_ABSOLUTE_PATH_PATTERN.match(
            normalized
        ):
            raise ValueError("relative_path must not be an absolute path")

        path = PurePosixPath(normalized)

        if ".." in path.parts:
            raise ValueError("relative_path cannot escape the repository root")

        if path == PurePosixPath("."):
            raise ValueError("relative_path must point to a file")

        return path.as_posix()


class SourceSnapshotUploadRequest(SourcePayloadBase):
    snapshot_hash: str = Field(pattern=HASH_PATTERN)
    head_commit: str | None = Field(
        default=None,
        pattern=COMMIT_PATTERN,
    )
    is_dirty: bool

    files: list[SourceFilePayload] = Field(default_factory=list)

    @field_validator("snapshot_hash")
    @classmethod
    def normalize_snapshot_hash(cls, value: str) -> str:
        return value.lower()

    @field_validator("head_commit")
    @classmethod
    def normalize_head_commit(cls, value: str | None) -> str | None:
        if value is None:
            return None

        return value.lower()

    @model_validator(mode="after")
    def validate_unique_file_paths(self) -> "SourceSnapshotUploadRequest":
        relative_paths = [source_file.relative_path for source_file in self.files]

        if len(relative_paths) != len(set(relative_paths)):
            raise ValueError("snapshot cannot contain duplicate relative_path values")

        return self


class SourceSnapshotUploadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: UUID
    project_id: UUID
    snapshot_hash: str

    status: Literal["accepted", "existing"]

    file_count: int = Field(ge=0)
    symbol_count: int = Field(ge=0)
    route_count: int = Field(ge=0)


class SourceSnapshotUploadItem(SourceSnapshotUploadRequest):
    source_version_key: UUID


class SourceSnapshotBatchUploadRequest(SourcePayloadBase):
    snapshots: list[SourceSnapshotUploadItem] = Field(min_length=1)


class SourceSnapshotBatchResultItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_version_key: UUID
    snapshot_hash: str
    status: Literal["accepted", "existing"]


class SourceSnapshotBatchUploadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[SourceSnapshotBatchResultItem]


class SourceResponseBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SourceSymbolResponse(SourceResponseBase):
    id: UUID
    symbol_type: str
    name: str
    qualified_name: str | None
    start_line: int | None
    end_line: int | None
    source_file_id: UUID


class SourceRouteResponse(SourceResponseBase):
    id: UUID
    method: str
    path: str
    handler: str | None
    start_line: int | None
    end_line: int | None
    source_file_id: UUID


class SourceFileResponse(SourceResponseBase):
    id: UUID
    relative_path: str
    file_hash: str
    language: str
    parse_status: str
    error: str | None
    source_snapshot_id: UUID
    source_symbols: list[SourceSymbolResponse]
    source_routes: list[SourceRouteResponse]


class SourceSnapshotResponse(SourceResponseBase):
    id: UUID
    project_id: UUID
    snapshot_hash: str
    head_commit: str | None
    is_dirty: bool
    created_at: datetime
    source_files: list[SourceFileResponse]


class SnapshotResolution(SourceResponseBase):
    model_config = ConfigDict(
        from_attributes=True,
        arbitrary_types_allowed=True,
    )

    status: Literal[
        "missing_key",
        "waiting_snapshot",
        "resolved",
        "conflict",
    ]
    source_version_key: UUID | None
    snapshot: SourceSnapshot | None
