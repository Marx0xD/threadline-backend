from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest

from app.features.flow_diagnostics.repository import (
    FlowDiagnosticReportRepository,
)
from app.features.flow_reconstruction.repository import (
    ReconstructedFlowCaseRepository,
)
from app.features.indexing_retrieval.artifact_loader import ArtifactLoader
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.schemas import (
    DatabaseInsightPayload,
    IndexableArtifact,
    RuntimeErrorPayload,
    SourceSymbolPayload,
)
from app.features.runtime_evidence.repository import RuntimeEvidenceRepository
from app.features.source_intelligence.repository import (
    SourceIntelligenceRepository,
)


PROJECT_ID = UUID("11111111-1111-1111-1111-111111111111")
ARTIFACT_ID = UUID("22222222-2222-2222-2222-222222222222")
SNAPSHOT_ID = UUID("33333333-3333-3333-3333-333333333333")
SOURCE_VERSION_KEY = UUID("44444444-4444-4444-4444-444444444444")


def _loader() -> ArtifactLoader:
    return ArtifactLoader(
        source_repository=Mock(spec=SourceIntelligenceRepository),
        runtime_repository=Mock(spec=RuntimeEvidenceRepository),
        diagnostic_repository=Mock(spec=FlowDiagnosticReportRepository),
        flow_repository=Mock(spec=ReconstructedFlowCaseRepository),
    )


def _runtime_event(**overrides):
    values = {
        "has_error": True,
        "error_type": "TimeoutError",
        "error_message": "Payment request timed out",
        "operation_id": "payments.charge",
        "route": "/payments",
        "source_version_key": SOURCE_VERSION_KEY,
        "flow_id": "flow-123",
        "raw_event": {},
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _database_insight(**overrides):
    values = {
        "insight_type": "SLOW_QUERY",
        "severity": "WARNING",
        "message": "Query exceeded expected duration",
        "query_pattern": "SELECT ...",
        "occurrences": 1,
    }
    values.update(overrides)
    return values


def _raw_event_with_insights(container_name, insights):
    if container_name is None:
        database = {"insights": insights}
    else:
        database = {container_name: {"insights": insights}}
    return {"database": database}


@pytest.mark.asyncio
async def test_load_source_symbol_maps_symbol_and_provenance():
    loader = _loader()
    source_file = SimpleNamespace(
        relative_path="app/payments.py",
        source_snapshot_id=SNAPSHOT_ID,
    )
    source_symbol = SimpleNamespace(
        id=ARTIFACT_ID,
        name="process_payment",
        symbol_type="function",
        start_line=10,
        end_line=20,
        source_file=source_file,
    )
    loader.source_repository.get_symbol_by_project_and_id.return_value = source_symbol

    result = await loader._load_source_symbol(PROJECT_ID, ARTIFACT_ID)

    loader.source_repository.get_symbol_by_project_and_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        symbol_id=ARTIFACT_ID,
    )
    assert result.project_id == PROJECT_ID
    assert result.artifact_id == ARTIFACT_ID
    assert result.artifact_path is None
    assert result.source_snapshot_id == SNAPSHOT_ID
    assert result.source_version_key is None
    assert result.flow_id is None
    assert isinstance(result.payload, SourceSymbolPayload)
    assert result.payload.name == "process_payment"
    assert result.payload.symbol_type == "function"
    assert result.payload.signature is None
    assert result.payload.docstring is None
    assert result.payload.file_path == "app/payments.py"
    assert result.payload.start_line == 10
    assert result.payload.end_line == 20


@pytest.mark.asyncio
async def test_load_source_symbol_raises_when_symbol_not_found():
    loader = _loader()
    loader.source_repository.get_symbol_by_project_and_id.return_value = None

    with pytest.raises(ValueError, match="Source symbol not found"):
        await loader._load_source_symbol(PROJECT_ID, ARTIFACT_ID)


@pytest.mark.asyncio
async def test_load_source_symbol_raises_when_source_file_missing():
    loader = _loader()
    loader.source_repository.get_symbol_by_project_and_id.return_value = (
        SimpleNamespace(source_file=None)
    )

    with pytest.raises(ValueError, match="Source file not found"):
        await loader._load_source_symbol(PROJECT_ID, ARTIFACT_ID)


@pytest.mark.asyncio
async def test_load_runtime_error_maps_event_and_provenance():
    loader = _loader()
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event()
    )

    result = await loader._load_runtime_error(PROJECT_ID, ARTIFACT_ID)

    loader.runtime_repository.get_event_by_project_and_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        event_id=ARTIFACT_ID,
    )
    assert result.project_id == PROJECT_ID
    assert result.artifact_id == ARTIFACT_ID
    assert result.artifact_path is None
    assert result.source_version_key == SOURCE_VERSION_KEY
    assert result.flow_id == "flow-123"
    assert isinstance(result.payload, RuntimeErrorPayload)
    assert result.payload.exception_type == "TimeoutError"
    assert result.payload.message == "Payment request timed out"
    assert result.payload.operation == "payments.charge"
    assert result.payload.route == "/payments"


@pytest.mark.asyncio
async def test_load_runtime_error_raises_when_event_not_found():
    loader = _loader()
    loader.runtime_repository.get_event_by_project_and_id.return_value = None

    with pytest.raises(ValueError, match="Runtime error event not found"):
        await loader._load_runtime_error(PROJECT_ID, ARTIFACT_ID)


@pytest.mark.asyncio
async def test_load_runtime_error_raises_when_event_is_not_an_error():
    loader = _loader()
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(has_error=False)
    )

    with pytest.raises(ValueError, match="is not an error event"):
        await loader._load_runtime_error(PROJECT_ID, ARTIFACT_ID)


@pytest.mark.asyncio
async def test_load_runtime_error_raises_when_error_message_missing():
    loader = _loader()
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(error_message=None)
    )

    with pytest.raises(ValueError, match="has no error message"):
        await loader._load_runtime_error(PROJECT_ID, ARTIFACT_ID)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("container_name", "artifact_path"),
    [
        (None, "raw_event.database.insights[0]"),
        ("summary", "raw_event.database.summary.insights[0]"),
        ("scope", "raw_event.database.scope.insights[0]"),
    ],
)
async def test_load_database_insight_resolves_supported_paths(
    container_name,
    artifact_path,
):
    loader = _loader()
    raw_event = _raw_event_with_insights(
        container_name,
        [_database_insight()],
    )
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(raw_event=raw_event)
    )

    result = await loader._load_database_insight(
        PROJECT_ID,
        ARTIFACT_ID,
        artifact_path,
    )

    loader.runtime_repository.get_event_by_project_and_id.assert_awaited_once_with(
        project_id=PROJECT_ID,
        event_id=ARTIFACT_ID,
    )
    assert result.project_id == PROJECT_ID
    assert result.artifact_id == ARTIFACT_ID
    assert result.artifact_path == artifact_path
    assert result.source_version_key == SOURCE_VERSION_KEY
    assert result.flow_id == "flow-123"
    assert isinstance(result.payload, DatabaseInsightPayload)
    assert result.payload.insight_type == "SLOW_QUERY"
    assert result.payload.description == "Query exceeded expected duration"
    assert result.payload.query_pattern == "SELECT ..."
    assert result.payload.occurrences == 1


@pytest.mark.asyncio
async def test_load_database_insight_resolves_requested_list_index():
    loader = _loader()
    raw_event = _raw_event_with_insights(
        None,
        [
            _database_insight(
                insight_type="FIRST",
                message="First insight",
            ),
            _database_insight(
                insight_type="SECOND",
                message="Second insight",
            ),
        ],
    )
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(raw_event=raw_event)
    )

    result = await loader._load_database_insight(
        PROJECT_ID,
        ARTIFACT_ID,
        "raw_event.database.insights[1]",
    )

    assert result.payload.insight_type == "SECOND"
    assert result.payload.description == "Second insight"


@pytest.mark.asyncio
async def test_load_database_insight_maps_actual_persisted_insight_shape():
    loader = _loader()
    persisted_insight = {
        "insight_type": "SLOW_QUERY",
        "severity": "WARNING",
        "message": "Query exceeded expected duration",
        "query": "SELECT * FROM payments",
        "count": 3,
    }
    raw_event = _raw_event_with_insights(None, [persisted_insight])
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(raw_event=raw_event)
    )

    result = await loader._load_database_insight(
        PROJECT_ID,
        ARTIFACT_ID,
        "raw_event.database.insights[0]",
    )

    assert result.payload.query_pattern == "SELECT * FROM payments"
    assert result.payload.occurrences == 3


@pytest.mark.asyncio
async def test_load_database_insight_requires_artifact_path():
    loader = _loader()

    with pytest.raises(ValueError, match="artifact_path is required"):
        await loader.load(
            PROJECT_ID,
            ArtifactType.DATABASE_INSIGHT,
            ARTIFACT_ID,
            artifact_path=None,
        )

    loader.runtime_repository.get_event_by_project_and_id.assert_not_called()


@pytest.mark.asyncio
async def test_load_database_insight_raises_when_runtime_event_not_found():
    loader = _loader()
    loader.runtime_repository.get_event_by_project_and_id.return_value = None

    with pytest.raises(ValueError, match="Runtime event not found"):
        await loader._load_database_insight(
            PROJECT_ID,
            ARTIFACT_ID,
            "raw_event.database.insights[0]",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "artifact_path",
    [
        "raw_event.database.unknown.insights[0]",
        "database.insights[0]",
        "raw_event.database.insights.foo",
    ],
)
async def test_resolve_database_insight_rejects_unsupported_path(artifact_path):
    loader = _loader()

    with pytest.raises(ValueError, match="Unsupported database insight"):
        loader._resolve_database_insight(
            raw_event={"database": {"insights": []}},
            artifact_path=artifact_path,
        )


def test_resolve_database_insight_raises_when_database_payload_missing():
    loader = _loader()

    with pytest.raises(ValueError, match="Database payload not found"):
        loader._resolve_database_insight(
            raw_event={},
            artifact_path="raw_event.database.insights[0]",
        )


@pytest.mark.parametrize("container_name", ["summary", "scope"])
def test_resolve_database_insight_raises_when_nested_container_missing(
    container_name,
):
    loader = _loader()

    with pytest.raises(ValueError, match=f"container '{container_name}' not found"):
        loader._resolve_database_insight(
            raw_event={"database": {}},
            artifact_path=f"raw_event.database.{container_name}.insights[0]",
        )


def test_resolve_database_insight_raises_when_insights_is_not_a_list():
    loader = _loader()

    with pytest.raises(ValueError, match="Database insights not found"):
        loader._resolve_database_insight(
            raw_event={"database": {"insights": "invalid"}},
            artifact_path="raw_event.database.insights[0]",
        )


def test_resolve_database_insight_raises_when_index_is_out_of_range():
    loader = _loader()

    with pytest.raises(ValueError, match="index 2 is out of range"):
        loader._resolve_database_insight(
            raw_event={"database": {"insights": [_database_insight()]}},
            artifact_path="raw_event.database.insights[2]",
        )


def test_resolve_database_insight_raises_when_entry_is_not_an_object():
    loader = _loader()

    with pytest.raises(ValueError, match="is not an object"):
        loader._resolve_database_insight(
            raw_event={"database": {"insights": ["invalid"]}},
            artifact_path="raw_event.database.insights[0]",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_value", [None, "", 123])
async def test_load_database_insight_requires_valid_insight_type(invalid_value):
    loader = _loader()
    insight = _database_insight(insight_type=invalid_value)
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(raw_event=_raw_event_with_insights(None, [insight]))
    )

    with pytest.raises(ValueError, match="valid insight_type"):
        await loader._load_database_insight(
            PROJECT_ID,
            ARTIFACT_ID,
            "raw_event.database.insights[0]",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_value", [None, "", 123])
async def test_load_database_insight_requires_valid_message(invalid_value):
    loader = _loader()
    insight = _database_insight(message=invalid_value)
    loader.runtime_repository.get_event_by_project_and_id.return_value = (
        _runtime_event(raw_event=_raw_event_with_insights(None, [insight]))
    )

    with pytest.raises(ValueError, match="valid message"):
        await loader._load_database_insight(
            PROJECT_ID,
            ARTIFACT_ID,
            "raw_event.database.insights[0]",
        )


@pytest.mark.asyncio
async def test_public_load_dispatches_supported_artifact_types():
    loader = _loader()
    expected = Mock(spec=IndexableArtifact)
    loader._load_source_symbol = AsyncMock(return_value=expected)
    loader._load_runtime_error = AsyncMock(return_value=expected)
    loader._load_database_insight = AsyncMock(return_value=expected)
    artifact_path = "raw_event.database.insights[0]"

    assert (
        await loader.load(PROJECT_ID, ArtifactType.SOURCE_SYMBOL, ARTIFACT_ID)
        is expected
    )
    assert (
        await loader.load(PROJECT_ID, ArtifactType.RUNTIME_ERROR, ARTIFACT_ID)
        is expected
    )
    assert (
        await loader.load(
            PROJECT_ID,
            ArtifactType.DATABASE_INSIGHT,
            ARTIFACT_ID,
            artifact_path,
        )
        is expected
    )
    loader._load_source_symbol.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_id=ARTIFACT_ID,
    )
    loader._load_runtime_error.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_id=ARTIFACT_ID,
    )
    loader._load_database_insight.assert_awaited_once_with(
        project_id=PROJECT_ID,
        artifact_id=ARTIFACT_ID,
        artifact_path=artifact_path,
    )


@pytest.mark.asyncio
async def test_public_load_flow_diagnostic_remains_unimplemented():
    loader = _loader()

    with pytest.raises(NotImplementedError, match="identity to be resolved"):
        await loader.load(
            PROJECT_ID,
            ArtifactType.FLOW_DIAGNOSTIC,
            ARTIFACT_ID,
        )


@pytest.mark.asyncio
async def test_public_load_rejects_unsupported_artifact_type():
    loader = _loader()

    with pytest.raises(ValueError, match="Unsupported artifact type: source_route"):
        await loader.load(
            PROJECT_ID,
            ArtifactType.SOURCE_ROUTE,
            uuid4(),
        )
