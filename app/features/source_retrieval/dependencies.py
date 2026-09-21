from typing import Annotated

from fastapi import Depends

from app.features.source_retrieval.connection_registry import SourceConnectionRegistry
from app.features.source_retrieval.pending_requests import PendingSourceRequests


source_connection_registry = SourceConnectionRegistry()
pending_source_requests = PendingSourceRequests()


def get_source_connection_registry() -> SourceConnectionRegistry:
    return source_connection_registry


def get_pending_source_requests() -> PendingSourceRequests:
    return pending_source_requests


SourceConnectionRegistryDep = Annotated[
    SourceConnectionRegistry,
    Depends(get_source_connection_registry),
]
PendingSourceRequestsDep = Annotated[
    PendingSourceRequests,
    Depends(get_pending_source_requests),
]
