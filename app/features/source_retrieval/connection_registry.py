import asyncio
from dataclasses import dataclass
from uuid import UUID

from fastapi import WebSocket

from app.features.source_retrieval.schemas import BackendSourceMessage


@dataclass(frozen=True)
class SourceConnectionKey:
    project_id: UUID
    source_snapshot_id: UUID
    source_version_key: UUID


class SourceClientConnection:
    def __init__(
        self,
        *,
        project_id: UUID,
        source_snapshot_id: UUID,
        source_version_key: UUID,
        websocket: WebSocket,
    ) -> None:
        self.project_id = project_id
        self.source_snapshot_id = source_snapshot_id
        self.source_version_key = source_version_key
        self.websocket = websocket
        self._send_lock = asyncio.Lock()

    @property
    def key(self) -> SourceConnectionKey:
        return SourceConnectionKey(
            project_id=self.project_id,
            source_snapshot_id=self.source_snapshot_id,
            source_version_key=self.source_version_key
        )

    async def send(
        self,
        message: BackendSourceMessage,
    ) -> None:
        """
        Serialize and send one backend -> source-client message.

        Responsibilities:
        - serialize concurrent writes using
        - send the message through the WebSocket
        """
        async with self._send_lock:
            with asyncio.timeout(5): # the size of hte message is relativly small , connection might be unhealthy if we cant send in that itme 
                await self.websocket.send_json(
                    message.model_dump(mode="json")
                )


class SourceConnectionRegistry:
    def __init__(self) -> None:
        self._connections: dict[
            SourceConnectionKey,
            SourceClientConnection,
        ] = {}

    def register(
        self,
        connection: SourceClientConnection,
    ) -> SourceClientConnection | None:
        """
        Register an active source client.

        Returns:
            The previous connection for this identity, if one existed.

        V1 behavior:
            A new connection replaces an existing connection
            with the same source identity.
        """
        key = connection.key
        previous_connection = self._connections.get(key)
        self._connections[key] = connection
        return previous_connection

    def unregister(
        self,
        key: SourceConnectionKey,
        *,
        expected_connection: SourceClientConnection | None = None,
    ) -> None:
        current_connection = self._connections.get(key)

        if current_connection is None:
            return

        if (
            expected_connection is not None
            and current_connection is not expected_connection
        ):
            return

        self._connections.pop(key, None)

    def get_connection(
        self,
        key: SourceConnectionKey,
    ) -> SourceClientConnection | None:
        """
        Return the active connection for this exact source identity.
        """
        connection = self._connections.get(key)
        return connection

    def has_connection(
        self,
        key: SourceConnectionKey,
    ) -> bool:
        return key in self._connections