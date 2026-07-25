import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.ingestion.extractor import ExtractedRuntimeEvent
from app.features.ingestion.models import RawRuntimeEvent


class IngestionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def save_events(
        self,
        extracted_events: list[ExtractedRuntimeEvent],
        project_id: uuid.UUID,
        ingestion_key_id: uuid.UUID | None,
    ) -> list[RawRuntimeEvent]:
        rows: list[RawRuntimeEvent] = []
        for extracted_event in extracted_events:
            row = IngestionRepository._to_raw_runtime_event_row(
                extracted_event=extracted_event,
                project_id=project_id,
                ingestion_key_id=ingestion_key_id,
            )
            rows.append(row)

        self.db.add_all(rows)
        await self.db.flush()

        return rows

    @staticmethod
    def _to_raw_runtime_event_row(
        extracted_event: ExtractedRuntimeEvent,
        project_id: uuid.UUID,
        ingestion_key_id: uuid.UUID | None,
    ) -> RawRuntimeEvent:
        return RawRuntimeEvent(
            project_id=project_id,
            ingestion_key_id=ingestion_key_id,

            sdk_name=extracted_event.sdk_name,
            sdk_version=extracted_event.sdk_version,

            event_id=extracted_event.event_id,
            event_kind=extracted_event.event_kind,
            status=extracted_event.event_status,
            event_family=extracted_event.event_family,
            event_phase=extracted_event.event_phase,

            service_name=extracted_event.service_name,
            environment=extracted_event.environment,

            flow_id=extracted_event.flow_id,
            parent_flow_id=extracted_event.parent_flow_id,
            correlation_id=extracted_event.correlation_id,

            operation_id=extracted_event.operation_id,
            parent_operation_id=extracted_event.parent_operation_id,

            trace_id=extracted_event.trace_id,
            span_id=extracted_event.span_id,
            parent_span_id=extracted_event.parent_span_id,

            event_timestamp=extracted_event.event_timestamp,
            duration_ms=extracted_event.duration_ms,

            transport=extracted_event.transport,
            route=extracted_event.route,
            http_method=extracted_event.http_method,
            http_url=extracted_event.http_url,
            http_status_code=extracted_event.http_status_code,

            db_system=extracted_event.db_system,
            db_driver=extracted_event.db_driver,
            db_query_count=extracted_event.db_query_count,
            db_failed_query_count=extracted_event.db_failed_query_count,
            db_total_duration_ms=extracted_event.db_total_duration_ms,
            db_slow_query_count=extracted_event.db_slow_query_count,
            db_unique_fingerprint_count=extracted_event.db_unique_fingerprint_count,
            db_repeated_fingerprint_count=extracted_event.db_repeated_fingerprint_count,

            has_error=extracted_event.has_error,
            is_terminal=extracted_event.is_terminal,
            is_custom_user_step=extracted_event.is_custom_user_step,

            error_type=extracted_event.error_type,
            error_message=extracted_event.error_message,

            raw_event=extracted_event.raw_event,
            classified_event=extracted_event.classified_event,
            indexed_fields=extracted_event.indexed_fields,
            metadata_json=extracted_event.metadata_json,
            source_version_key=extracted_event.source_version_key,
        )
