from uuid import UUID
from typing import Annotated

from fastapi import Depends, Header, WebSocketException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.features.source_retrieval.connection_registry import SourceConnectionRegistry
from app.features.source_retrieval.pending_requests import PendingSourceRequests
from app.features.threadline_project.service import ThreadlineProjectService


source_connection_registry = SourceConnectionRegistry()
pending_source_requests = PendingSourceRequests()


def get_source_connection_registry() -> SourceConnectionRegistry:
    return source_connection_registry


def get_pending_source_requests() -> PendingSourceRequests:
    return pending_source_requests


async def get_source_client_project_id(
    db: AsyncSession = Depends(get_db_session),
    ingestion_key: Annotated[
        str | None,
        Header(alias="X-Threadline-Ingestion-Key"),
    ] = None,
) -> UUID:
    """Authenticate a source client with the existing ingestion-key contract."""
    if not ingestion_key:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION)

    service = ThreadlineProjectService(db)
    try:
        key_metadata = await service.resolve_ingestion_key(ingestion_key)
        project_id = (
            key_metadata.project_id_fk if key_metadata is not None else None
        )
    except Exception as exc:
        if db.in_transaction():
            await db.rollback()
        raise WebSocketException(
            code=status.WS_1011_INTERNAL_ERROR,
        ) from exc

    # The WebSocket can be long-lived; do not retain an idle DB transaction.
    if db.in_transaction():
        await db.rollback()

    if project_id is None:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION)
    return project_id


SourceConnectionRegistryDep = Annotated[
    SourceConnectionRegistry,
    Depends(get_source_connection_registry),
]
PendingSourceRequestsDep = Annotated[
    PendingSourceRequests,
    Depends(get_pending_source_requests),
]
SourceClientProjectIdDep = Annotated[
    UUID,
    Depends(get_source_client_project_id),
]
