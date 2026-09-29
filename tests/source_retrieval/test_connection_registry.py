from typing import Any, cast
from uuid import uuid4

from app.features.source_retrieval.connection_registry import (
    SourceClientConnection,
    SourceConnectionKey,
    SourceConnectionRegistry,
)


def make_connection(*, key: SourceConnectionKey) -> SourceClientConnection:
    return SourceClientConnection(
        project_id=key.project_id,
        source_snapshot_id=key.source_snapshot_id,
        source_version_key=key.source_version_key,
        websocket=cast(Any, object()),
    )


def make_key() -> SourceConnectionKey:
    return SourceConnectionKey(
        project_id=uuid4(),
        source_snapshot_id=uuid4(),
        source_version_key=uuid4(),
    )


def test_registers_and_retrieves_connection_by_exact_identity() -> None:
    registry = SourceConnectionRegistry()
    key = make_key()
    connection = make_connection(key=key)

    previous = registry.register(connection)

    assert previous is None
    assert registry.has_connection(key) is True
    assert registry.get_connection(key) is connection


def test_different_identity_components_do_not_match_connection() -> None:
    registry = SourceConnectionRegistry()
    key = make_key()
    registry.register(make_connection(key=key))

    different_keys = (
        SourceConnectionKey(uuid4(), key.source_snapshot_id, key.source_version_key),
        SourceConnectionKey(key.project_id, uuid4(), key.source_version_key),
        SourceConnectionKey(key.project_id, key.source_snapshot_id, uuid4()),
    )

    for different_key in different_keys:
        assert registry.get_connection(different_key) is None
        assert registry.has_connection(different_key) is False


def test_registering_same_key_returns_and_replaces_previous_connection() -> None:
    registry = SourceConnectionRegistry()
    key = make_key()
    previous = make_connection(key=key)
    replacement = make_connection(key=key)
    registry.register(previous)

    replaced = registry.register(replacement)

    assert replaced is previous
    assert registry.get_connection(key) is replacement


def test_stale_cleanup_does_not_remove_replacement_connection() -> None:
    registry = SourceConnectionRegistry()
    key = make_key()
    stale = make_connection(key=key)
    replacement = make_connection(key=key)
    registry.register(stale)
    registry.register(replacement)

    registry.unregister(key, expected_connection=stale)

    assert registry.get_connection(key) is replacement


def test_active_connection_cleanup_removes_exact_connection() -> None:
    registry = SourceConnectionRegistry()
    key = make_key()
    connection = make_connection(key=key)
    registry.register(connection)

    registry.unregister(key, expected_connection=connection)

    assert registry.get_connection(key) is None
    assert registry.has_connection(key) is False
