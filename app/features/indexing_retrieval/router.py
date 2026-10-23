from typing import Annotated

from fastapi import APIRouter, Body

from app.common.schemas import ApiResponse
from app.features.flow_reconstruction.dependencies.flow_project_id_dep import (
    FlowProjectIdDep,
)
from app.features.indexing_retrieval.dependencies.get_retrieval_service import (
    RetrievalServiceDep,
)
from app.features.indexing_retrieval.schemas import RetrievalResult

router = APIRouter(prefix="/indexing-retrieval", tags=["Indexing and Retrieval"])


@router.post(
    "/projects/{project_id}/search", response_model=ApiResponse[list[RetrievalResult]]
)
async def search_indexed_documents(
    project_id: FlowProjectIdDep,
    service: RetrievalServiceDep,
    query: Annotated[str, Body()],
    top_k: Annotated[int, Body()] = 5,
) -> ApiResponse[list[RetrievalResult]]:
    results = await service.retrieve(
        project_id=project_id,
        query=query,
        top_k=top_k,
    )

    return ApiResponse(data=results)
