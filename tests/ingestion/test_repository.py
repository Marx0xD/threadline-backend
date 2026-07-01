from datetime import datetime, timezone
from uuid import uuid4

from app.features.ingestion.extractor import ExtractedRuntimeEvent
from app.features.ingestion.repository import IngestionRepository


def make_extracted_event(**overrides: object) -> ExtractedRuntimeEvent:
    data = {
        "sdk_name": "threadline-python-sdk",
        "sdk_version": "0.1.0",
        "event_id": "evt-1",
        "event_kind": "http.request.started",
        "event_status": "started",
        "event_family": "http",
        "event_phase": "started",
        "service_name": "orders-api",
        "environment": "test",
        "flow_id": "flow-1",
        "parent_flow_id": None,
        "correlation_id": "corr-1",
        "operation_id": "op-1",
        "parent_operation_id": None,
        "trace_id": None,
        "span_id": None,
        "parent_span_id": None,
        "event_timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "duration_ms": None,
        "transport": "http",
        "route": "/orders/{order_id}",
        "http_method": "GET",
        "http_url": "https://example.test/orders/123",
        "http_status_code": None,
        "db_system": None,
        "db_driver": None,
        "db_query_count": None,
        "db_failed_query_count": None,
        "db_total_duration_ms": None,
        "db_slow_query_count": None,
        "db_unique_fingerprint_count": None,
        "db_repeated_fingerprint_count": None,
        "has_error": False,
        "is_terminal": False,
        "is_custom_user_step": False,
        "error_type": None,
        "error_message": None,
        "raw_event": {"event_id": "evt-1"},
        "classified_event": {"family": "http"},
        "indexed_fields": {"event": {"kind": "http.request.started"}},
        "metadata_json": {"schema": "raw_runtime_event.v1"},
    }
    data.update(overrides)
    return ExtractedRuntimeEvent(**data)


def test_raw_runtime_event_row_includes_project_and_ingestion_key_ids() -> None:
    project_id = uuid4()
    ingestion_key_id = uuid4()

    row = IngestionRepository._to_raw_runtime_event_row(
        extracted_event=make_extracted_event(),
        project_id=project_id,
        ingestion_key_id=ingestion_key_id,
    )

    assert row.project_id == project_id
    assert row.ingestion_key_id == ingestion_key_id

