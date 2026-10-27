from typing import Annotated

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader


threadline_ingestion_key_header = APIKeyHeader(
    name="X-Threadline-Ingestion-Key",
    scheme_name="ThreadlineIngestionKey",
    description="Project-scoped ingestion key issued by Threadline.",
    auto_error=False,
)


def require_http_ingestion_key(
    ingestion_key: Annotated[
        str | None,
        Security(threadline_ingestion_key_header),
    ],
) -> str:
    """Require an ingestion credential before resolving ingestion services."""
    if not ingestion_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Threadline ingestion key required",
        )
    return ingestion_key


HTTPIngestionKeyDep = Annotated[str, Depends(require_http_ingestion_key)]
