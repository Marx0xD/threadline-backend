import logging
from json import JSONDecodeError

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from pydantic import TypeAdapter, ValidationError

from app.features.source_retrieval.connection_registry import SourceClientConnection
from app.features.source_retrieval.dependencies import (
    PendingSourceRequestsDep,
    SourceClientProjectIdDep,
    SourceConnectionRegistryDep,
)
from app.features.source_retrieval.exceptions import SourceClientCommunicationError
from app.features.source_retrieval.schemas import (
    ExactSourceResponse,
    SourceClientHello,
    SourceClientMessage,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/source-retrieval", tags=["source-retrieval"])
source_client_message_adapter: TypeAdapter[SourceClientMessage] = TypeAdapter(
    SourceClientMessage
)


async def _close_safely(websocket: WebSocket, *, code: int) -> None:
    try:
        await websocket.close(code=code)
    except (RuntimeError, WebSocketDisconnect):
        pass


@router.websocket("/ws")
async def source_client_websocket(
    websocket: WebSocket,
    registry: SourceConnectionRegistryDep,
    pending_requests: PendingSourceRequestsDep,
    ingestion_project_id: SourceClientProjectIdDep,
) -> None:
    await websocket.accept()
    connection: SourceClientConnection | None = None

    try:
        try:
            hello = SourceClientHello.model_validate(await websocket.receive_json())
        except (JSONDecodeError, TypeError, ValidationError, ValueError):
            await _close_safely(websocket, code=status.WS_1008_POLICY_VIOLATION)
            return

        if hello.project_id != ingestion_project_id:
            await _close_safely(websocket, code=status.WS_1008_POLICY_VIOLATION)
            return

        connection = SourceClientConnection(
            project_id=hello.project_id,
            source_snapshot_id=hello.source_snapshot_id,
            source_version_key=hello.source_version_key,
            websocket=websocket,
        )
        registry.register(connection)

        while True:
            try:
                message = source_client_message_adapter.validate_python(
                    await websocket.receive_json()
                )
            except (JSONDecodeError, TypeError, ValidationError, ValueError):
                await _close_safely(
                    websocket,
                    code=status.WS_1008_POLICY_VIOLATION,
                )
                return

            if not isinstance(message, ExactSourceResponse):
                await _close_safely(
                    websocket,
                    code=status.WS_1008_POLICY_VIOLATION,
                )
                return

            pending_requests.resolve(
                request_id=message.payload.request_id,
                response=message,
                expected_connection=connection,
            )
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Source client WebSocket transport failed")
        await _close_safely(websocket, code=status.WS_1011_INTERNAL_ERROR)
    finally:
        if connection is not None:
            registry.unregister(
                connection.key,
                expected_connection=connection,
            )
            pending_requests.fail_for_connection(
                connection,
                SourceClientCommunicationError(
                    "The source-client connection closed before responding."
                ),
            )
