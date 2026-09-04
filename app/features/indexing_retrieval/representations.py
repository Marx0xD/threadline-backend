from app.features.indexing_retrieval.schemas import (
    IndexableArtifact,
    RuntimeErrorPayload,
    SourceSymbolPayload,
    FlowDiagnosticPayload,
    DatabaseInsightPayload,
)


class SemanticRepresentationBuilder:
    VERSION = 1

    def build(
        self,
        artifact: IndexableArtifact,
    ) -> str:
        artifact_payload = artifact.payload
        
        if isinstance(artifact_payload, RuntimeErrorPayload):
            return self.build_runtime_error(artifact_payload)
        if isinstance(artifact_payload, SourceSymbolPayload):
            return self.build_source_symbol(artifact_payload)
        if isinstance(artifact_payload, FlowDiagnosticPayload):
            return self.build_flow_diagnostic(artifact_payload)
        if isinstance(artifact_payload, DatabaseInsightPayload):
            return self.build_database_insight(artifact_payload)
        raise ValueError(
            f"Unsupported artifact payload: {type(artifact_payload).__name__}"
        )

    def build_runtime_error(
        self,
        payload: RuntimeErrorPayload,
    ) -> str:
        parts = [
            f"artifact_type: {payload.artifact_type.value}",
            f"exception_type: {payload.exception_type}" if payload.exception_type is not None else None,
            f"message: {payload.message}" if payload.message is not None else None,
            f"operation: {payload.operation}" if payload.operation is not None else None,
            f"route: {payload.route}" if payload.route is not None else None,
        ]
        return "\n".join(part for part in parts if part is not None)

    def build_source_symbol(
        self,
        payload: SourceSymbolPayload,
    ) -> str:
        parts = [
            f"artifact_type: {payload.artifact_type.value}",
            f"name: {payload.name}" if payload.name is not None else None,
            f"symbol_type: {payload.symbol_type}" if payload.symbol_type is not None else None,
            f"signature: {payload.signature}" if payload.signature is not None else None,
            f"file_path: {payload.file_path}" if payload.file_path is not None else None,
            f"start_line: {payload.start_line}" if payload.start_line is not None else None,
            f"end_line: {payload.end_line}" if payload.end_line is not None else None,
            f"docstring: {payload.docstring}" if payload.docstring is not None else None,
        ]
        return "\n".join(part for part in parts if part is not None)

    def build_flow_diagnostic(
        self,
        payload: FlowDiagnosticPayload,
    ) -> str:
        parts = [
            f"artifact_type: {payload.artifact_type.value}",
            f"rule: {payload.rule}",
            f"severity: {payload.severity}",
            f"finding: {payload.finding}",
            f"evidence: {payload.evidence}" if payload.evidence is not None else None,
        ]

        return "\n".join(part for part in parts if part is not None)


    def build_database_insight(
        self,
        payload: DatabaseInsightPayload,
    ) -> str:
        parts = [
            f"artifact_type: {payload.artifact_type.value}",
            f"insight_type: {payload.insight_type}",
            f"description: {payload.description}",
            f"query_pattern: {payload.query_pattern}" if payload.query_pattern is not None else None,
            f"occurrences: {payload.occurrences}" if payload.occurrences is not None else None,
        ]

        return "\n".join(part for part in parts if part is not None)