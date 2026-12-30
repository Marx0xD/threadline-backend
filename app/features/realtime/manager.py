import asyncio
import logging
from collections import defaultdict
from typing import Any
from uuid import UUID

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class RealtimeConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[UUID, set[WebSocket]] = defaultdict(set)

    async def connect(
        self,
        project_id: UUID,
        websocket: WebSocket,
    ) -> None:
        self._connections[project_id].add(websocket)

    def disconnect(
        self,
        project_id: UUID,
        websocket: WebSocket,
    ) -> None:
        project_connections = self._connections.get(project_id)
        if project_connections is None:
            return

        project_connections.discard(websocket)
        if not project_connections:
            self._connections.pop(project_id, None)

    async def broadcast(
        self,
        project_id: UUID,
        payload: dict[str, Any],
    ) -> None:
        project_connections = tuple(self._connections.get(project_id, ()))
        if not project_connections:
            return

        send_results = await asyncio.gather(
            *(
                self._send(websocket, payload, project_id)
                for websocket in project_connections
            )
        )

        for websocket, sent in zip(project_connections, send_results, strict=True):
            if not sent:
                self.disconnect(project_id, websocket)

    @staticmethod
    async def _send(
        websocket: WebSocket,
        payload: dict[str, Any],
        project_id: UUID,
    ) -> bool:
        try:
            async with asyncio.timeout(5):
                await websocket.send_json(payload)
            return True
        except Exception:
            logger.warning(
                "Removing failed realtime WebSocket for project_id=%s",
                project_id,
                exc_info=True,
            )
            return False


connection_manager = RealtimeConnectionManager()
