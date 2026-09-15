import re
import uuid
from typing import Any

from app.features.flow_diagnostics.repository import (
    FlowDiagnosticReportRepository,
)
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.schemas import (
    DatabaseInsightPayload,
    IndexableArtifact,
    RuntimeErrorPayload,
    SourceSymbolPayload,
)
from app.features.runtime_evidence.repository import (
    RuntimeEvidenceRepository,
)
from app.features.source_intelligence.repository import (
    SourceIntelligenceRepository,
)

_DATABASE_INSIGHT_PATH_PATTERN = re.compile(
    r"^raw_event\.database"
    r"(?:\.(summary|scope))?"
    r"\.insights\[(\d+)\]$"
)


class ArtifactLoader:
    def __init__(
        self,
        source_repository: SourceIntelligenceRepository,
        runtime_repository: RuntimeEvidenceRepository,
        diagnostic_repository: FlowDiagnosticReportRepository,
        flow_repository: ReconstructedFlowCaseRepository,
    ) -> None:
        self.source_repository = source_repository
        self.runtime_repository = runtime_repository
        self.diagnostic_repository = diagnostic_repository
        self.flow_repository = flow_repository

    async def load(
        self,
        project_id: uuid.UUID,
        artifact_type: ArtifactType,
        artifact_id: uuid.UUID,
        artifact_path: str | None = None,
    ) -> IndexableArtifact:
        if artifact_type == ArtifactType.SOURCE_SYMBOL:
            return await self._load_source_symbol(
                project_id=project_id,
                artifact_id=artifact_id,
            )

        if artifact_type == ArtifactType.RUNTIME_ERROR:
            return await self._load_runtime_error(
                project_id=project_id,
                artifact_id=artifact_id,
            )

        if artifact_type == ArtifactType.FLOW_DIAGNOSTIC:
            return await self._load_flow_diagnostic(
                project_id=project_id,
                artifact_id=artifact_id,
            )

        if artifact_type == ArtifactType.DATABASE_INSIGHT:
            return await self._load_database_insight(
                project_id=project_id,
                artifact_id=artifact_id,
                artifact_path=artifact_path,
            )

        raise ValueError(
            f"Unsupported artifact type: {artifact_type.value}"
        )

    async def _load_source_symbol(
        self,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
    ) -> IndexableArtifact:
        source_symbol = (
            await self.source_repository.get_symbol_by_project_and_id(
                project_id=project_id,
                symbol_id=artifact_id,
            )
        )

        if source_symbol is None:
            raise ValueError(
                "Source symbol not found for "
                f"project_id={project_id}, artifact_id={artifact_id}"
            )

        source_file = source_symbol.source_file

        if source_file is None:
            raise ValueError(
                "Source file not found for "
                f"source_symbol_id={artifact_id}"
            )

        source_symbol_payload = SourceSymbolPayload(
            artifact_type=ArtifactType.SOURCE_SYMBOL,
            name=source_symbol.name,
            symbol_type=source_symbol.symbol_type,
            signature=None,
            file_path=source_file.relative_path,
            start_line=source_symbol.start_line,
            end_line=source_symbol.end_line,
            docstring=None,
        )

        return IndexableArtifact(
            project_id=project_id,
            artifact_id=artifact_id,
            artifact_path=None,
            source_snapshot_id=source_file.source_snapshot_id,
            source_version_key=None,
            flow_id=None,
            payload=source_symbol_payload,
        )

    async def _load_runtime_error(
        self,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
    ) -> IndexableArtifact:
        runtime_error = (
            await self.runtime_repository.get_event_by_project_and_id(
                project_id=project_id,
                event_id=artifact_id,
            )
        )

        if runtime_error is None:
            raise ValueError(
                "Runtime error event not found for "
                f"project_id={project_id}, artifact_id={artifact_id}"
            )

        if not runtime_error.has_error:
            raise ValueError(
                f"Runtime event {artifact_id} is not an error event"
            )

        if runtime_error.error_message is None:
            raise ValueError(
                f"Runtime error event {artifact_id} has no error message"
            )

        runtime_error_payload = RuntimeErrorPayload(
            artifact_type=ArtifactType.RUNTIME_ERROR,
            exception_type=runtime_error.error_type,
            message=runtime_error.error_message,
            operation=runtime_error.operation_id,
            route=runtime_error.route,
        )

        return IndexableArtifact(
            project_id=project_id,
            artifact_id=artifact_id,
            artifact_path=None,
            source_snapshot_id=None,
            source_version_key=runtime_error.source_version_key,
            flow_id=runtime_error.flow_id,
            payload=runtime_error_payload,
        )

    async def _load_flow_diagnostic(
        self,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
    ) -> IndexableArtifact:
        raise NotImplementedError(
            "Flow diagnostic loading requires the diagnostic "
            "artifact identity to be resolved first."
        )

    async def _load_database_insight(
        self,
        project_id: uuid.UUID,
        artifact_id: uuid.UUID,
        artifact_path: str | None = None,
    ) -> IndexableArtifact:
        if artifact_path is None:
            raise ValueError(
                "artifact_path is required for DATABASE_INSIGHT"
            )

        runtime_event = (
            await self.runtime_repository.get_event_by_project_and_id(
                project_id=project_id,
                event_id=artifact_id,
            )
        )

        if runtime_event is None:
            raise ValueError(
                "Runtime event not found for database insight "
                f"project_id={project_id}, artifact_id={artifact_id}"
            )

        insight = self._resolve_database_insight(
            raw_event=runtime_event.raw_event,
            artifact_path=artifact_path,
        )

        insight_type = insight.get("insight_type")
        message = insight.get("message")

        if not isinstance(insight_type, str) or not insight_type:
            raise ValueError(
                f"Database insight at {artifact_path} "
                "does not contain a valid insight_type"
            )

        if not isinstance(message, str) or not message:
            raise ValueError(
                f"Database insight at {artifact_path} "
                "does not contain a valid message"
            )

        query_pattern = insight.get("query")
        if query_pattern is None:
            query_pattern = insight.get("query_pattern")

        occurrences = insight.get("count")
        if occurrences is None:
            occurrences = insight.get("occurrences")

        database_insight_payload = DatabaseInsightPayload(
            artifact_type=ArtifactType.DATABASE_INSIGHT,
            insight_type=insight_type,
            description=message,
            query_pattern=query_pattern,
            occurrences=occurrences,
        )

        return IndexableArtifact(
            project_id=project_id,
            artifact_id=artifact_id,
            artifact_path=artifact_path,
            source_snapshot_id=None,
            source_version_key=runtime_event.source_version_key,
            flow_id=runtime_event.flow_id,
            payload=database_insight_payload,
        )

    def _resolve_database_insight(
        self,
        *,
        raw_event: dict[str, Any],
        artifact_path: str,
    ) -> dict[str, Any]:
        match = _DATABASE_INSIGHT_PATH_PATTERN.fullmatch(
            artifact_path
        )

        if match is None:
            raise ValueError(
                "Unsupported database insight artifact path: "
                f"{artifact_path}"
            )

        container_name, index_value = match.groups()
        index = int(index_value)

        database = raw_event.get("database")

        if not isinstance(database, dict):
            raise ValueError(
                "Database payload not found for artifact path: "
                f"{artifact_path}"
            )

        container = database

        if container_name is not None:
            nested_container = database.get(container_name)

            if not isinstance(nested_container, dict):
                raise ValueError(
                    f"Database container '{container_name}' not found "
                    f"for artifact path: {artifact_path}"
                )

            container = nested_container

        insights = container.get("insights")

        if not isinstance(insights, list):
            raise ValueError(
                "Database insights not found for artifact path: "
                f"{artifact_path}"
            )

        if index >= len(insights):
            raise ValueError(
                f"Database insight index {index} is out of range "
                f"for artifact path: {artifact_path}"
            )

        insight = insights[index]

        if not isinstance(insight, dict):
            raise ValueError(
                f"Database insight at {artifact_path} is not an object"
            )

        return insight
