import logging
from json import JSONDecodeError
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.database.session import AsyncSessionLocal
from app.features.authentication.exceptions import InvalidKeycloakSubjectError
from app.features.authentication.get_jwt_verifier import get_jwt_verifier
from app.features.authentication.jwt_verifier import InvalidAccessTokenError
from app.features.authentication.schemas import AuthenticatedUser
from app.features.authentication.user_service import ThreadlineUserService
from app.features.realtime.manager import connection_manager
from app.features.threadline_project.service import ThreadlineProjectService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/realtime", tags=["Realtime"])


async def _close_safely(websocket: WebSocket, *, code: int) -> None:
    try:
        await websocket.close(code=code)
    except (RuntimeError, WebSocketDisconnect):
        pass


@router.websocket("/ws/projects/{project_id}")
async def project_realtime(
    websocket: WebSocket,
    project_id: str,
) -> None:
    await websocket.accept()

    internal_project_id: UUID | None = None

    try:
        try:
            payload = await websocket.receive_json()
            token = payload.get("access_token") if isinstance(payload, dict) else None

            if not isinstance(token, str) or not token:
                await _close_safely(
                    websocket,
                    code=status.WS_1008_POLICY_VIOLATION,
                )
                return

            claims = await run_in_threadpool(get_jwt_verifier().verify, token)
            username = claims.get("preferred_username")
            if not isinstance(username, str) or not username:
                raise ValueError("Access token username is missing")

            authenticated_user = AuthenticatedUser(
                subject=claims["sub"],
                username=username,
                email=claims.get("email"),
            )

        except (
            InvalidAccessTokenError,
            KeyError,
            JSONDecodeError,
            TypeError,
            ValidationError,
            ValueError,
        ):
            await _close_safely(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
            )
            return

        try:
            async with AsyncSessionLocal() as db:
                user_service = ThreadlineUserService(db)
                project_service = ThreadlineProjectService(db)

                user, _ = await user_service.resolve_or_create(
                    authenticated_user.subject,
                    authenticated_user.username,
                )

                project = await project_service.get_project_by_id(
                    project_id,
                    owner_id=user.id,
                )

                if project is not None:
                    internal_project_id = project.id

        except InvalidKeycloakSubjectError:
            await _close_safely(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
            )
            return

        if internal_project_id is None:
            await _close_safely(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
            )
            return

        await connection_manager.connect(
            project_id=internal_project_id,
            websocket=websocket,
        )

        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        pass

    except Exception:
        logger.exception("Realtime WebSocket failure")
        await _close_safely(
            websocket,
            code=status.WS_1011_INTERNAL_ERROR,
        )

    finally:
        if internal_project_id is not None:
            connection_manager.disconnect(
                project_id=internal_project_id,
                websocket=websocket,
            )
