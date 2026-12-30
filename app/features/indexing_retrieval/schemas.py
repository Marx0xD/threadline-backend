
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.features.indexing_retrieval.enums import ArtifactType


class SourceSymbolPayload(BaseModel):
    artifact_type: Literal[ArtifactType.SOURCE_SYMBOL]

    name: str
    symbol_type: str
    signature: str | None = None
    file_path: str
    start_line: int | None = None
    end_line: int | None = None
    docstring: str | None = None


class RuntimeErrorPayload(BaseModel):
    artifact_type: Literal[ArtifactType.RUNTIME_ERROR]

    exception_type: str | None = None
    message: str
    operation: str | None = None
    route: str | None = None


class FlowDiagnosticPayload(BaseModel):
    artifact_type: Literal[ArtifactType.FLOW_DIAGNOSTIC]

    rule: str
    severity: str
    finding: str
    evidence: str | None = None


class DatabaseInsightPayload(BaseModel):
    artifact_type: Literal[ArtifactType.DATABASE_INSIGHT]

    insight_type: str
    description: str
    query_pattern: str | None = None
    occurrences: int | None = None


IndexablePayload = Annotated[
    SourceSymbolPayload | RuntimeErrorPayload | FlowDiagnosticPayload | DatabaseInsightPayload,
    Field(discriminator="artifact_type"),
]


class IndexableArtifact(BaseModel):
    project_id: uuid.UUID
    artifact_id: uuid.UUID
    artifact_path: str | None = None

    source_snapshot_id: uuid.UUID | None = None
    source_version_key: uuid.UUID | None = None
    flow_id: str | None = None

    payload: IndexablePayload
    
class RetrievalResult(BaseModel):
    indexed_document_id: uuid.UUID

    project_id: uuid.UUID
    artifact_type: ArtifactType
    artifact_id: uuid.UUID
    artifact_path: str | None = None

    semantic_text: str

    source_snapshot_id: uuid.UUID | None = None
    source_version_key: uuid.UUID | None = None
    flow_id: str | None = None

    distance: float