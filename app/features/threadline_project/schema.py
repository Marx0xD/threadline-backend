from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.features.threadline_project.models import ThreadlineProject


@dataclass(slots=True)
class ProjectCreateServiceResult:
    project: ThreadlineProject
    ingestion_key: str
    key_prefix: str


class ProjectCreateRequest(BaseModel):
    project_name: str = Field(..., min_length=1, max_length=120)


class ProjectResponse(BaseModel):
    id: UUID
    project_id: str
    project_name: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IngestionKeyResponse(BaseModel):
    id: UUID
    key_name: str
    key_prefix: str
    created_at: datetime
    updated_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ProjectCreatedResponse(BaseModel):
    project: ProjectResponse

    # Raw ingestion key is returned only once when the project is created.
    ingestion_key: str
    key_prefix: str


class ProjectListResponse(BaseModel):
    projects: list[ProjectResponse]


class ProjectDetailResponse(BaseModel):
    project: ProjectResponse
    ingestion_keys: list[IngestionKeyResponse]


class GeneratedIngestionKey(BaseModel):
    # Internal service helper.
    # Do not return this whole object from the API because it contains key_hash.
    raw_key: str
    key_prefix: str
    key_hash: str


@dataclass(slots=True)
class RotateIngestionKeyServiceResult:
    ingestion_key: str
    key_prefix: str
